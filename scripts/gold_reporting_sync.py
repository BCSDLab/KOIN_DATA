"""Atomically copy Gold dashboard facts to the existing reporting database."""
import argparse
import csv
import io
import json
import os
from contextlib import closing
from pathlib import Path

from google.auth import load_credentials_from_file

from google.cloud import bigquery
import psycopg2
from psycopg2 import sql
from sqlalchemy.engine import make_url

from gold_feature_mau import FEATURE_ACTIVITY_SQL, activity_policy, policy_fingerprint

PROJECT = "kap-chat"
LOCATION = "asia-northeast3"
MAX_BYTES = 128 * 1024**2
SOURCES = {
    "service_usage_daily": ("vw_service_usage_daily", """
        event_dt, reporting_service_key, service_label,
        TO_HEX(SHA256(CONCAT(@salt, user_pseudo_id))) AS user_pseudo_id,
        platform_dominant, is_observed
    """, """
        event_dt date, reporting_service_key text, service_label text,
        user_pseudo_id text, platform_dominant text, is_observed boolean
    """, "event_dt, platform_dominant, service_label"),
    "service_graph_readiness": ("vw_service_graph_readiness", """
        reporting_service_key, service_label, graph_type, metric_dt, period_n, period_label,
        step_no, step_label, TO_HEX(SHA256(CONCAT(@salt, user_pseudo_id))) AS user_pseudo_id,
        max_step_reached, metric_ready, platform_dominant,
        TO_HEX(SHA256(CONCAT(@salt, observation_user_id))) AS observation_user_id,
        observation_window_available, formal_publication_verified, observation_return_platforms,
        history_start_dt, history_end_dt, cohort_observation_label
    """, """
        reporting_service_key text, service_label text, graph_type text, metric_dt date,
        period_n integer, period_label text, step_no integer, step_label text,
        user_pseudo_id text, max_step_reached integer, metric_ready boolean,
        platform_dominant text, observation_user_id text, observation_window_available boolean,
        formal_publication_verified boolean, observation_return_platforms text[],
        history_start_dt date, history_end_dt date, cohort_observation_label text
    """, "graph_type, service_label, platform_dominant, metric_dt"),
    "feature_mau_activity": (None, None,
        "event_dt date, user_pseudo_id text, platform text", "event_dt, platform"),
    "monthly_kpi_activity": ("vw_monthly_kpi_activity", """
        event_dt, TO_HEX(SHA256(CONCAT(@salt, user_pseudo_id))) AS user_pseudo_id, platform, is_new
    """, "event_dt date, user_pseudo_id text, platform text, is_new boolean", "event_dt, platform"),
}

# The monthly KPI view includes the existing pre-Gold history. Track its
# dependencies as well as those of the two published Gold tables.
TABLES = (
    "gold.mart_kpi_user_daily", "gold.mart_service_metrics_daily",
    "silver.silver_events_v2", "silver.silver__users",
    *(f"gold.{view}" for view, *_ in SOURCES.values() if view),
)


def fingerprint(client):
    result = {}
    for name in TABLES:
        table = client.get_table(f"{PROJECT}.{name}")
        result[name] = [table.etag, table.modified.isoformat()]
    result["feature_mau_policy"] = policy_fingerprint()
    return result


def copy_value(value):
    if value is None:
        return "__KOIN_NULL__"
    if isinstance(value, list):
        return "{" + ",".join(json.dumps(item, ensure_ascii=False) for item in value) + "}"
    if value == "__KOIN_NULL__":
        raise ValueError("Unexpected reserved CSV marker in reporting facts")
    return value


def copy_page(cur, name, page):
    with io.StringIO() as batch:
        writer = csv.writer(batch, lineterminator="\r\n")
        for row in page:
            writer.writerow(map(copy_value, row.values()))
        batch.seek(0)
        command = sql.SQL("COPY {} FROM STDIN WITH (FORMAT CSV, NULL '__KOIN_NULL__')")
        cur.copy_expert(command.format(sql.Identifier(name)).as_string(cur), batch)


def publish(pg, client):
    with pg, pg.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '15s'")
        cur.execute("SELECT pg_try_advisory_xact_lock(941242660)")
        if not cur.fetchone()[0]:
            raise RuntimeError("Reporting sync already running")
        cur.execute("SELECT salt, source_versions FROM reporting_internal.sync_state WHERE singleton")
        secret, last_version = cur.fetchone()
        before = fingerprint(client)
        if before == last_version:
            return {"status": "covered"}

        counts = {}
        billed = 0
        for name, (view, columns, _, _) in SOURCES.items():
            target = sql.Identifier("reporting", name)
            temp = sql.Identifier(name)
            cur.execute(sql.SQL("CREATE TEMP TABLE {} (LIKE {}) ON COMMIT DROP").format(temp, target))
            parameters = [bigquery.ScalarQueryParameter("salt", "STRING", secret)]
            if name == "feature_mau_activity":
                start, rules = activity_policy()
                statement = FEATURE_ACTIVITY_SQL
                parameters.extend([
                    bigquery.ScalarQueryParameter("feature_start", "DATE", start),
                    bigquery.ScalarQueryParameter("feature_contracts", "STRING", rules),
                ])
            else:
                statement = f"SELECT {columns} FROM `{PROJECT}.gold.{view}`"
            config = bigquery.QueryJobConfig(
                maximum_bytes_billed=MAX_BYTES,
                query_parameters=parameters,
            )
            job = client.query(statement, job_config=config)
            rows = job.result(timeout=300, page_size=3000)
            for page in rows.pages:
                copy_page(cur, name, page)
            billed += job.total_bytes_billed or 0
            cur.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(temp))
            count = cur.fetchone()[0]
            if count != rows.total_rows or (count == 0 and view is not None):
                raise RuntimeError(f"Reporting row count mismatch for {name}")
            counts[name] = count

        if fingerprint(client) != before:
            raise RuntimeError("Reporting inputs changed during export")

        for name in SOURCES:
            target = sql.Identifier("reporting", name)
            cur.execute(sql.SQL("DELETE FROM {}").format(target))
            cur.execute(sql.SQL("INSERT INTO {} SELECT * FROM {}").format(target, sql.Identifier(name)))
        cur.execute("""
            UPDATE reporting_internal.sync_state
            SET source_versions = %s, counts = %s, refreshed_at = clock_timestamp()
            WHERE singleton
        """, (json.dumps(before), json.dumps(counts)))
        return {"status": "published", "rows": counts, "bytes_billed": billed}


def connect_reporting(*, initialize=False):
    if initialize:
        # Provisioning runs as an operator outside the task runtime.
        url = make_url(os.environ["AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"])
    else:
        path = Path(os.environ.get("KOIN_DATA_GOLD_REPORTING_DSN_FILE",
                                   "/secrets/koin-gold-reporting-postgres.dsn"))
        try:
            url = make_url(path.read_text(encoding="utf8").strip())
        except Exception:
            raise RuntimeError("Gold reporting writer connection is missing or invalid") from None
        if url.get_backend_name() != "postgresql" or url.database != "koin_reporting":
            raise ValueError("Gold reporting requires a dedicated PostgreSQL connection")
    return psycopg2.connect(
        host=url.host, port=url.port, user=url.username, password=url.password,
        dbname="koin_reporting", connect_timeout=10, application_name="gold_reporting",
    )


def initialize(pg):
    with pg, pg.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS reporting")
        cur.execute("CREATE SCHEMA IF NOT EXISTS reporting_internal")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS reporting_internal.sync_state (
                singleton boolean PRIMARY KEY CHECK (singleton), salt text NOT NULL,
                source_versions jsonb, counts jsonb, refreshed_at timestamptz
            )
        """)
        cur.execute("""
            INSERT INTO reporting_internal.sync_state (singleton, salt)
            VALUES (TRUE, replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''))
            ON CONFLICT (singleton) DO NOTHING
        """)
        for name, (_, _, definition, index_columns) in SOURCES.items():
            table = sql.Identifier("reporting", name)
            cur.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(table, sql.SQL(definition)))
            cur.execute(sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {} ({})").format(
                sql.Identifier(f"{name}_filter_idx"), table, sql.SQL(index_columns)
            ))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    with closing(connect_reporting(initialize=args.initialize)) as pg:
        if args.initialize:
            initialize(pg)
        else:
            keyfile = Path(os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "/secrets/gcp-service-account.json"))
            credentials = None
            if keyfile.is_file():
                credentials, _ = load_credentials_from_file(
                    str(keyfile), scopes=["https://www.googleapis.com/auth/cloud-platform"]
                )
            client = bigquery.Client(project=PROJECT, location=LOCATION, credentials=credentials)
            print(json.dumps(publish(pg, client)))


if __name__ == "__main__":
    main()
