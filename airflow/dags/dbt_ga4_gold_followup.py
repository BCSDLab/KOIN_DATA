"""Gold 입력 대기 재개용 DAG. 일별 직접 연결 모드에서는 수동 복구용이며 별도 시간표나 Silver 실행은 없다."""
import os
if (os.getenv('DBT_TARGET'),os.getenv('KOIN_DATA_GCP_PROJECT')) in (('prod','kap-chat'),('dev','koin-stage-438512'),('stage','koin-stage-438512')):
    from dbt_ga4_gold_refresh import approval,refresh,writer_pool
    config=approval()
    if config and config.get('input_wait_enabled') is True:
        import pendulum
        from airflow.sdk import DAG
        from airflow.providers.standard.operators.python import PythonOperator
        with DAG(dag_id='dbt_ga4_gold_followup',schedule=None,start_date=pendulum.datetime(2026,11,29,tz='Asia/Seoul'),catchup=False,max_active_runs=1,is_paused_upon_creation=True,tags=['gold','input-wait', 'production' if config['project']=='kap-chat' else 'stage'],doc_md=__doc__) as dag:
            reconcile_gold=PythonOperator(task_id='resume_pending_gold',python_callable=refresh,op_kwargs={'drain':True,'run_key':"{{ (dag_run.conf or {}).get('run_key', '') }}",'end_date':"{{ (dag_run.conf or {}).get('end_date', '') }}"},retries=0,pool=writer_pool(config),pool_slots=1)
