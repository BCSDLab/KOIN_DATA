"""Stage-only delayed-export executor. No production or Gold writes."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import uuid
from zoneinfo import ZoneInfo

from dbt_ga4_late_policy import STAGE,STATE_KEY,check_env,digest,parse_day,make_plan,check_select,build_script,query_budget

from dbt_ga4_mapping_contract import mapping_contract, mapping_fingerprint, pending_compatible, validate_mapping_snapshot

LOCATION="asia-northeast3"

def stage_sources_ready(start_date,end_date,**_):
    """Stage 기존 daily/monthly 쓰기 전에 미도착/빈 원천을 기다린다."""
    from google.cloud import bigquery
    contract=check_env(os.environ)
    first,last=parse_day(start_date),parse_day(end_date)
    if first>last:
        raise ValueError("Invalid source readiness window")
    # Model's previous-day/15-minute lookback is part of required inputs.
    dates=[(first-dt.timedelta(days=1)+dt.timedelta(days=n)).strftime("%Y%m%d")
           for n in range((last-first).days+2)]
    source=contract["KOIN_DATA_GA4_PROJECT"]+"."+contract["KOIN_DATA_GA4_DATASET"]
    query=("SELECT table_id,row_count FROM `"+source+".__TABLES__` "
           "WHERE table_id IN UNNEST(@tables)")
    client=bigquery.Client(project=STAGE,location=LOCATION)
    config=bigquery.QueryJobConfig(maximum_bytes_billed=query_budget({},os.environ),query_parameters=[
        bigquery.ArrayQueryParameter("tables","STRING",["events_"+d for d in dates])])
    found={r.table_id:r.row_count for r in client.query(query,location=LOCATION,job_config=config).result()}
    return all(found.get("events_"+d,0)>0 for d in dates)

def execution_signature(project,mapping):
    files=sorted((project/"models"/"silver").rglob("*.sql"))
    files+=sorted((project/"macros").glob("silver*.sql"))
    signature=digest({str(p.relative_to(project)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    # Include this executor/policy, not unrelated Gold files.
    signature=digest({"models":signature,"runtime":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "mapping":mapping,"contract_code":hashlib.sha256(Path(__file__).with_name("dbt_ga4_mapping_contract.py").read_bytes()).hexdigest(),
                      "selection_code":hashlib.sha256(Path(__file__).with_name("dbt_ga4_silver_selection.py").read_bytes()).hexdigest(),
                      "policy":hashlib.sha256(Path(__file__).with_name("dbt_ga4_late_policy.py").read_bytes()).hexdigest()})
    return signature

def run_late_arrivals(**context):
    from airflow.sdk import Variable
    from google.cloud import bigquery
    from google.api_core.exceptions import NotFound,Conflict
    contract=check_env(os.environ)
    mapping=mapping_contract()
    fingerprint=mapping_fingerprint(mapping)
    conf=(context["dag_run"].conf or {})
    maximum_bytes_billed=query_budget(conf,os.environ)
    state=Variable.get(STATE_KEY,default={},deserialize_json=True)
    if conf.get("execute_stage") is not True and state.get("enabled") is not True:
        raise ValueError("First manual Stage run requires execute_stage=true")
    start=state.get("start_date") or conf.get("start_date")
    parse_day(start)
    identity=digest({"output":STAGE,"sources":contract})
    if state and state.get("contract")!=identity:
        raise ValueError("State/source contract changed; explicit review required")
    state.update(start_date=start,contract=identity,enabled=True)
    state.setdefault("versions",{})
    client=bigquery.Client(project=STAGE,location=LOCATION)
    today=dt.datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    project=Path("/opt/airflow/dbt")
    log_root=Path("/opt/airflow/logs/stage_late_arrivals")
    log_root.mkdir(parents=True,exist_ok=True)
    signature=execution_signature(project,mapping)
    compatible=pending_compatible(state.get("pending"),signature,fingerprint,
                                  plan_only=conf.get("plan_only") is True)

    def save():
        Variable.set(STATE_KEY,state,serialize_json=True)

    def metadata():
        src=contract["KOIN_DATA_GA4_PROJECT"]+"."+contract["KOIN_DATA_GA4_DATASET"]
        sql=("SELECT table_id,row_count,creation_time,last_modified_time FROM `"+src+".__TABLES__` "
             "WHERE REGEXP_CONTAINS(table_id,r'^events_[0-9]{8}$')")
        return {r.table_id[-8:]:{"rows":r.row_count,"created":r.creation_time,"modified":r.last_modified_time}
                for r in client.query(sql,location=LOCATION,job_config=bigquery.QueryJobConfig(
                    maximum_bytes_billed=maximum_bytes_billed)).result()}

    def desired(date,tables):
        return make_plan(date,(parse_day(date)+dt.timedelta(days=1)).strftime("%Y%m%d"),
                         tables,{},signature,1)["ready"]

    def submit_pending():
        validate_mapping_snapshot(fingerprint)
        pending=state["pending"]
        path=Path(pending["sql_path"]).resolve()
        if log_root.resolve() not in path.parents:
            raise ValueError("Untrusted SQL journal")
        sql=path.read_text()
        if hashlib.sha256(sql.encode()).hexdigest()!=pending["sql_hash"]:
            raise ValueError("SQL journal changed")
        try:
            job=client.get_job(pending["job_id"],location=LOCATION)
        except NotFound:
            try:
                job=client.query(sql,job_id=pending["job_id"],location=LOCATION,
                    job_retry=None,job_config=bigquery.QueryJobConfig(
                        use_legacy_sql=False,maximum_bytes_billed=maximum_bytes_billed,
                        labels={"scope":"stage-only","task":"ga4-late-arrivals"}))
            except Conflict:
                job=client.get_job(pending["job_id"],location=LOCATION)
        # Error or timeout preserves pending. Never blindly submit a new Job ID.
        rows=list(job.result(timeout=900))
        if job.error_result:
            raise RuntimeError("BigQuery job requires review: "+pending["job_id"])
        fresh=desired(pending["date"],metadata())
        matched=bool(fresh and fresh[0]["version"]==pending["version"])
        if matched:
            state["versions"][pending["date"]]=pending["version"]
        state["last_result"]={"date":pending["date"],"job_id":job.job_id,
            "source_stable":matched,"verify_only":pending["verify_only"],
            "events":int(rows[0]["events"]) if rows else None}
        state.pop("pending")
        save()
        return state["last_result"]

    if conf.get("plan_only") is True:
        proposal=make_plan(start,today,metadata(),state,signature,int(conf.get("max_dates",4)))
        proposal["pending_job"]=state.get("pending",{}).get("job_id")
        proposal["pending_compatible"]=compatible
        proposal["mapping_fingerprint"]=fingerprint
        return proposal

    recovered=None
    if state.get("pending"):
        recovered=submit_pending()

    tables=metadata()
    limit=int(conf.get("max_dates",4))
    plan=make_plan(start,today,tables,state,signature,limit)
    results=[]
    for item in plan["ready"]:
        date=item["date"]
        # Re-evaluate just before calculation; if changed, leave for a new plan.
        fresh=desired(date,metadata())
        if not fresh or fresh[0]["version"]!=item["version"]:
            continue
        work=log_root/(date+"_"+uuid.uuid4().hex)
        work.mkdir()
        target=work/"target"
        validate_mapping_snapshot(fingerprint)
        variables={**mapping["vars"],"start_date":date,"end_date":date,"reconcile_window":False}
        cmd=["/home/airflow/dbt-venv/bin/dbt","--no-partial-parse","--no-use-colors","compile",
             "--project-dir",str(project),"--profiles-dir",str(project),"--target","dev",
             "--select","silver__users","silver_events_v2","--target-path",str(target),
             "--vars",json.dumps(variables)]
        env=dict(os.environ,DBT_SEND_ANONYMOUS_USAGE_STATS="false",DBT_LOG_PATH=str(work/"dbt_logs"))
        with (work/"compile.log").open("w") as stream:
            subprocess.run(cmd,env=env,stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=600)
        manifest=json.loads((target/"manifest.json").read_text())
        queries={}
        columns={}
        for name in ("silver__users","silver_events_v2"):
            node=manifest["nodes"]["model.koin_data."+name]
            if (node["database"],node["schema"],node["alias"])!=(STAGE,"silver",name):
                raise ValueError("Compiled output outside Stage Silver")
            sql=check_select(node["compiled_code"],contract,
                             mapping_enabled=mapping["vars"].get("silver_logging_v1_enabled") is True)
            # Dry-run schema validation before any write, matching on_schema_change=fail.
            dry=client.query(sql,location=LOCATION,
                job_config=bigquery.QueryJobConfig(dry_run=True,use_query_cache=False))
            if dry.total_bytes_processed is None or dry.total_bytes_processed>maximum_bytes_billed:
                raise ValueError("Stage candidate exceeds configured byte limit: "+name)
            actual=client.get_table(STAGE+".silver."+name)
            if [(f.name,f.field_type) for f in dry.schema]!=[(f.name,f.field_type) for f in actual.schema]:
                raise ValueError("Compiled schema changed: "+name)
            queries[name]=sql
            columns[name]=[f.name for f in actual.schema]
        verify=conf.get("verify_existing") is True
        sql=build_script(queries["silver__users"],queries["silver_events_v2"],date,
                         columns["silver__users"],columns["silver_events_v2"],verify)
        path=work/"execution.sql"
        path.write_text(sql)
        state["pending"]={"date":date,"version":item["version"],"signature":signature,
            "mapping_fingerprint":fingerprint,
            "verify_only":verify,"job_id":"stage_ga4_late_"+date+"_"+uuid.uuid4().hex,
            "sql_path":str(path),"sql_hash":hashlib.sha256(sql.encode()).hexdigest()}
        save()  # Journal before submit; same Job ID is used for recovery.
        results.append(submit_pending())
    final=make_plan(start,today,metadata(),state,signature,limit)
    state["last_plan"]={"pending":final["pending"],"remaining":len(final["ready"])+len(final["backlog"]),
                        "as_of_kst":today}
    save()
    # Pending input remains explicit, never certified complete for Gold.
    return {"results":results,"recovered":recovered,"remaining":state["last_plan"],
            "caught_up_to_observed_daily":not final["pending"] and not final["ready"] and not final["backlog"],
            "coverage_verified":False}
