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
    project=p.get('project')
    if project not in ('kap-chat','koin-stage-438512') or not p.get('evidence'):
        raise ValueError('Gold 운영 승인 프로젝트/근거가 필요합니다.')
    if p.get('max_bytes')!=1024**3 or p.get('mode')!='provisional':
        raise ValueError('Gold 잠정 모드/비용 상한이 계약과 다릅니다.')
    allowed_targets=('prod',) if project=='kap-chat' else ('dev','stage')
    if os.environ.get('DBT_TARGET') not in allowed_targets or os.environ.get('KOIN_DATA_GCP_PROJECT')!=project:
        raise ValueError('Gold 운영 갱신은 운영 target/project에서만 허용합니다.')
    return p


def refresh(run_key=None, end_date=None, drain=False, wait_for_input=False):
    p=approval()
    if p is None:raise ValueError('Gold refresh approval removed after DAG parse')
    # This package is pinned and reviewed during deployment. No Git pull or pip
    # installation occurs in scheduled work.
    package='_gold_refresh' if p['project']=='kap-chat' else '_gold_refresh_stage'
    script=Path('/opt/airflow/dbt')/package/'scripts/gold_production_refresh.py'
    env=dict(os.environ)
    env['KOIN_DATA_GOLD_OUTPUT_PROJECT']=p['project']
    if p['project']=='koin-stage-438512':env['PATH']='/home/airflow/dbt-venv/bin:'+env.get('PATH','')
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
    waiting=p.get('input_wait_enabled') is True
    if drain and not waiting:raise ValueError('Gold follow-up is not enabled')
    if waiting:script=script.with_name('gold_input_readiness.py')
    command=['/home/airflow/dbt-venv/bin/python',str(script),'--state-dir','/opt/airflow/logs/gold-refresh','--max-bytes',str(p['max_bytes']),'--execute']
    if drain:command+=['--drain']
    if run_key or end_date:
        if not run_key or not end_date:raise ValueError('Both source run-key and end-date required')
        command+=['--run-key',run_key,'--end-date',end_date]
    elif not drain:raise ValueError('Gold request required')
    result=subprocess.run(command,check=not waiting,env=env)
    if waiting and result.returncode==75:
        if wait_for_input:return False
        from airflow.exceptions import AirflowSkipException
        raise AirflowSkipException('Gold 입력 대기: 기존 정상본 유지, 후속 DAG에서 다시 확인합니다.')
    if waiting and result.returncode:
        raise subprocess.CalledProcessError(result.returncode,command)
    return True


def writer_pool(p):
    return 'koin_prod_silver_writes' if p['project']=='kap-chat' else 'koin_stage_silver_writes'

def attach(dag, end_date):
    p=approval()
    if p is None:return
    leaves=list(dag.leaves)
    with dag:
        if p.get('orchestration_mode')=='inline_after_silver':
            if p.get('input_wait_enabled') is not True:raise ValueError('Inline Gold requires readiness guard')
            from airflow.providers.standard.sensors.python import PythonSensor
            # Silver 완료 뒤 같은 DAG에서 Gold까지 확인한다. 대기 중에는 pool을 반환한다.
            # 18시간 제한으로 다음 날 09시 DAG를 계속 막지 않는다. timeout은 성공이 아니다.
            task=PythonSensor(task_id='refresh_provisional_gold',python_callable=refresh,
                op_kwargs={'run_key':'{{ dag.dag_id }}:{{ run_id }}','end_date':end_date,
                           'drain':True,'wait_for_input':True},
                mode='reschedule',poke_interval=900,timeout=18*60*60,soft_fail=False,
                trigger_rule='all_success',retries=0,pool=writer_pool(p),pool_slots=1)
        elif p.get('input_wait_enabled') is True:
            from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
            # 모든 Silver leaf 성공 후 호출만 한다. 계산은 Gold 전용 DAG 하나에서 수행한다.
            # 같은 1-slot pool을 쓰므로 여기서 자식 완료를 기다리면 안 된다.
            task=TriggerDagRunOperator(task_id='trigger_gold_refresh',trigger_dag_id='dbt_ga4_gold_followup',
                trigger_run_id='gold__{{ dag.dag_id }}__{{ run_id }}',
                conf={'run_key':'{{ dag.dag_id }}:{{ run_id }}','end_date':end_date},
                wait_for_completion=False,reset_dag_run=False,skip_when_already_exists=True,
                trigger_rule='all_success',retries=0,pool=writer_pool(p),pool_slots=1)
        else:
            from airflow.providers.standard.operators.python import PythonOperator
            task=PythonOperator(task_id='refresh_provisional_gold',python_callable=refresh,
                op_kwargs={'run_key':'{{ dag.dag_id }}:{{ run_id }}','end_date':end_date},
                retries=0,pool=writer_pool(p),pool_slots=1)
    for leaf in leaves:leaf >> task
    serialize(dag)


def serialize(dag):
    p=approval()
    if p is None:return
    for task in dag.tasks:
        task.pool=writer_pool(p)
        task.pool_slots=1
