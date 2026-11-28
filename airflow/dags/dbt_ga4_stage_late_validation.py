"""Manual-only Stage validation; no timetable and no publication DML path."""
import os

if (os.getenv("DBT_TARGET") == "dev"
        and os.getenv("KOIN_DATA_GCP_PROJECT") == "koin-stage-438512"
        and os.getenv("KOIN_DATA_SILVER_V2_ONLY", "").lower() == "true"):
    import pendulum
    from datetime import timedelta
    from airflow.sdk import DAG, Variable
    from airflow.providers.standard.operators.python import PythonOperator
    from dbt_ga4_late_policy import STATE_KEY, check_env
    from dbt_ga4_late_runtime import run_late_arrivals

    def validate_existing_only(**context):
        check_env(os.environ)
        conf = context["dag_run"].conf or {}
        if (conf.get("execute_stage") is not True
                or conf.get("start_date") != "20261103"
                or conf.get("max_dates") != 4
                or (conf.get("plan_only") is True) == (conf.get("verify_existing") is True)):
            raise ValueError("Only bounded plan-only or existing-data verification is allowed")
        if set(conf) - {"execute_stage", "start_date", "max_dates", "plan_only", "verify_existing"}:
            raise ValueError("Unexpected validation configuration")
        state = Variable.get(STATE_KEY, default={}, deserialize_json=True)
        if state.get("pending") and state["pending"].get("verify_only") is not True:
            raise ValueError("Non-verification pending job must be reconciled separately")
        return run_late_arrivals(**context)

    with DAG(
        dag_id="dbt_ga4_stage_late_validation",
        schedule=None,
        start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Seoul"),
        catchup=False,
        max_active_runs=1,
        is_paused_upon_creation=False,
        tags=["silver", "stage", "manual-validation"],
        doc_md=__doc__,
    ) as dag:
        reconcile = PythonOperator(
            task_id="reconcile",
            python_callable=validate_existing_only,
            pool="koin_stage_silver_writes",
            pool_slots=1,
            retries=0,
            execution_timeout=timedelta(minutes=25),
        )
