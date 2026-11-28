"""Stage-only hourly delayed GA4 export catch-up. Initially paused."""
import os

# This module registers no DAG in production.
if (os.getenv("DBT_TARGET")=="dev"
        and os.getenv("KOIN_DATA_GCP_PROJECT")=="koin-stage-438512"
        and os.getenv("KOIN_DATA_SILVER_V2_ONLY","").lower()=="true"):
    import pendulum
    from airflow.sdk import DAG
    from airflow.providers.standard.operators.python import PythonOperator
    from dbt_ga4_late_runtime import run_late_arrivals

    with DAG(
        dag_id="dbt_ga4_stage_late_arrivals",
        schedule="30 * * * *",
        start_date=pendulum.datetime(2026,11,1,tz="Asia/Seoul"),
        catchup=False,
        max_active_runs=1,
        is_paused_upon_creation=True,
        tags=["silver","stage","late-arrivals"],
        doc_md=__doc__,
    ) as dag:
        reconcile=PythonOperator(
            task_id="reconcile",
            python_callable=run_late_arrivals,
            pool="koin_stage_silver_writes",
            pool_slots=1,
            do_xcom_push=True,
            retries=0,
        )
