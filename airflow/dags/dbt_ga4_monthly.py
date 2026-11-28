"""GA4 Silver 모델의 월간 보정 dbt 파이프라인.

`airflow_monthly` 태그 모델만 실행한다. 예정 실행일 기준 30일 전부터 실제
실행일의 어제까지 처리한다. silver__users는 reconcile_window=true로 실행해 기존
사용자의 first_seen_at, last_seen_at, gender, major만 보정한다.
최초 적재 완료 설정을 켜기 전에는 두 후보의 dbt task를 만들지 않는다.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.python import PythonOperator
from airflow.providers.standard.sensors.external_task import ExternalTaskSensor
from cosmos import DbtDag
from dbt_ga4_mapping_contract import mapping_vars, mapping_contract, mapping_fingerprint, validate_mapping_snapshot
from dbt_ga4_common import (
    SCHEDULE_TIMEZONE,
    create_cron_schedule,
    create_execution_config,
    create_profile_config,
    create_project_config,
    create_render_config,
    silver_execution_options,
)
from dbt_ga4_monthly_dates import (
    monthly_daily_logical_date,
    monthly_date_var,
    prepare_monthly_window,
)
from dbt_ga4_silver_selection import validate_silver_environment, v2_execution_enabled, v2_only_enabled


def prepare_validated_monthly_window(stage_v2_required=False, mapping_snapshot=None, **context):
    validate_silver_environment(require_v2=stage_v2_required)
    validate_mapping_snapshot(mapping_snapshot)
    return prepare_monthly_window(**context)


dbt_ga4_monthly = DbtDag(
    dag_id="dbt_ga4_monthly",
    project_config=create_project_config(),
    profile_config=create_profile_config(),
    execution_config=create_execution_config(),
    render_config=create_render_config("airflow_monthly"),
    operator_args={
        **silver_execution_options(),
        "vars": {
            **mapping_vars(),
            "start_date": "{{ monthly_date_var(ti.xcom_pull(task_ids='validate_dates'), 'start_date') }}",
            "end_date": "{{ monthly_date_var(ti.xcom_pull(task_ids='validate_dates'), 'end_date') }}",
            "reconcile_window": True,
        }
    },
    user_defined_macros={"monthly_date_var": monthly_date_var},
    # 지연 실행도 실제 실행일의 09시 daily 성공을 확인한다.
    schedule=create_cron_schedule("0 12 1 * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SCHEDULE_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=5),
    },
    tags=["dbt", "ga4", "silver", "monthly"],
    doc_md=__doc__,
)

# 날짜 계획에 해당하는 일간 실행이 끝난 뒤 월간 보정을 시작한다.
_dbt_root_tasks = list(dbt_ga4_monthly.roots)

with dbt_ga4_monthly:
    wait_for_daily = ExternalTaskSensor(
        task_id="wait_for_daily",
        external_dag_id="dbt_ga4_daily",
        external_task_id=None,
        execution_date_fn=monthly_daily_logical_date,
        allowed_states=["success"],
        failed_states=["failed"],
        check_existence=True,
        mode="reschedule",
        poke_interval=60,
        timeout=6 * 60 * 60,
    )
    validate_dates = PythonOperator(
        task_id="validate_dates",
        python_callable=prepare_validated_monthly_window,
        op_kwargs={"stage_v2_required": v2_execution_enabled(),
                   "mapping_snapshot": mapping_fingerprint(mapping_contract())},
    )
    validate_dates >> wait_for_daily
    _stage_write_ready = wait_for_daily
    if v2_only_enabled():
        from airflow.providers.standard.sensors.python import PythonSensor
        from dbt_ga4_late_runtime import stage_sources_ready
        stage_sources = PythonSensor(
            task_id="wait_for_stage_monthly_sources",
            python_callable=stage_sources_ready,
            op_kwargs={
                "start_date": "{{ monthly_date_var(ti.xcom_pull(task_ids='validate_dates'), 'start_date') }}",
                "end_date": "{{ monthly_date_var(ti.xcom_pull(task_ids='validate_dates'), 'end_date') }}",
            },
            mode="reschedule",poke_interval=900,timeout=18*60*60,
            pool="default_pool",
        )
        wait_for_daily >> stage_sources
        _stage_write_ready = stage_sources
    for _root in _dbt_root_tasks:
        _stage_write_ready >> _root

# User MERGE must finish before Event V2 partition replacement.
if 'silver__users.run' in dbt_ga4_monthly.task_dict and 'silver_events_v2.run' in dbt_ga4_monthly.task_dict:
    dbt_ga4_monthly.get_task('silver__users.run') >> dbt_ga4_monthly.get_task('silver_events_v2.run')

# Serialize monthly repairs with daily Silver and provisional Gold writes.
from dbt_ga4_gold_refresh import serialize as _serialize_gold_writers
_serialize_gold_writers(dbt_ga4_monthly)
