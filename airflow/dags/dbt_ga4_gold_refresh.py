"""명시적 운영 승인 파일이 있을 때만 Silver 뒤에 잠정 Gold 갱신을 연결한다."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess

CONFIG = Path(__file__).with_name('gold_refresh_approval.json')


def approval():
    if not CONFIG.exists():return None
    p=json.loads(CONFIG.read_text())
    if p.get('enabled') is not True:return None
    if p.get('project')!='kap-chat' or not p.get('evidence'):
        raise ValueError('Gold 운영 승인 프로젝트/근거가 필요합니다.')
    if p.get('max_bytes')!=1024**3 or p.get('mode')!='provisional':
        raise ValueError('Gold 잠정 모드/비용 상한이 계약과 다릅니다.')
    if os.environ.get('DBT_TARGET')!='prod' or os.environ.get('KOIN_DATA_GCP_PROJECT')!='kap-chat':
        raise ValueError('Gold 운영 갱신은 운영 target/project에서만 허용합니다.')
    return p


def refresh(run_key, end_date):
    p=approval()
    if p is None:raise ValueError('Gold refresh approval removed after DAG parse')
    # This package is pinned and reviewed during deployment. No Git pull or pip
    # installation occurs in scheduled work.
    script=Path('/opt/airflow/dbt/_gold_refresh/scripts/gold_production_refresh.py')
    env=dict(os.environ)
    env.pop('PYTHONPATH',None)  # dbt plugin discovery must not import Airflow DAG modules.
    if p.get('services_enabled') is True:
        env['KOIN_DATA_GOLD_ALL_SERVICES_ENABLED']='true'
    else:
        env.pop('KOIN_DATA_GOLD_ALL_SERVICES_ENABLED',None)
    # 환경 상속만으로 저장 구조를 바꾸지 않는다. 전환 검증 후 승인 파일로 선택한다.
    layout=p.get('storage_layout','four_table_v1')
    if layout not in ('four_table_v1','two_table_v1') or (layout=='two_table_v1' and p.get('services_enabled') is not True):
        raise ValueError('Invalid Gold storage layout approval')
    env['KOIN_DATA_GOLD_STORAGE_LAYOUT']=layout
    subprocess.run(['/home/airflow/dbt-venv/bin/python',str(script),
        '--state-dir','/opt/airflow/logs/gold-refresh','--run-key',run_key,
        '--end-date',end_date,'--max-bytes',str(p['max_bytes']),'--execute'],check=True,env=env)


def attach(dag, end_date):
    if approval() is None:return
    from airflow.providers.standard.operators.python import PythonOperator
    leaves=list(dag.leaves)
    with dag:
        task=PythonOperator(task_id='refresh_provisional_gold',python_callable=refresh,
            op_kwargs={'run_key':'{{ dag.dag_id }}:{{ run_id }}','end_date':end_date},
            retries=0,pool='koin_prod_silver_writes',pool_slots=1)
    for leaf in leaves:leaf >> task
    serialize(dag)


def serialize(dag):
    if approval() is None:return
    for task in dag.tasks:
        task.pool='koin_prod_silver_writes'
        task.pool_slots=1
