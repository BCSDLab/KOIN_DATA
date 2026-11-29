"""입력 대기 중인 Gold만 매시간 확인한다. Silver 작업은 실행하지 않는다."""
import os
if os.getenv('DBT_TARGET')=='prod' and os.getenv('KOIN_DATA_GCP_PROJECT')=='kap-chat':
    from dbt_ga4_gold_refresh import approval,refresh
    config=approval()
    if config and config.get('input_wait_enabled') is True:
        import pendulum
        from airflow.sdk import DAG
        from airflow.providers.standard.operators.python import PythonOperator
        with DAG(dag_id='dbt_ga4_gold_followup',schedule='30 * * * *',start_date=pendulum.datetime(2026,11,29,tz='Asia/Seoul'),catchup=False,max_active_runs=1,is_paused_upon_creation=True,tags=['gold','production','input-wait'],doc_md=__doc__) as dag:
            reconcile_gold=PythonOperator(task_id='resume_pending_gold',python_callable=refresh,op_kwargs={'drain':True},retries=0,pool='koin_prod_silver_writes',pool_slots=1)
