"""GA4 Silver 모델을 일별 증분 처리하는 dbt 파이프라인.

`airflow_daily` 태그 모델을 Cosmos task로 렌더링한다. 기본은 기존
silver_events만 실행하고, 최초 적재 완료 설정을 켠 뒤에만 전환 후보인
silver_events_v2, silver__users를 함께 실행한다.
Stage의 KOIN_DATA_SILVER_V2_ONLY=true에서는 최초 적재 검증 후 두 모델만 실행한다.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from cosmos import DbtDag
from dbt_ga4_mapping_contract import mapping_vars
from dbt_ga4_common import (
    SCHEDULE_TIMEZONE,
    create_cron_schedule,
    create_date_validation_task,
    create_date_vars,
    create_execution_config,
    create_profile_config,
    create_project_config,
    create_render_config,
    silver_execution_options,
)

# GA4는 확정 데이터를 최근 며칠에 걸쳐 갱신하므로 매 실행 3일치를 다시 만든다.
# insert_overwrite라 파티션이 통째로 교체되어 삭제·변경까지 반영된다.
DAILY_LOOKBACK_DAYS = 3

dbt_ga4_daily = DbtDag(
    dag_id="dbt_ga4_daily",
    project_config=create_project_config(),
    profile_config=create_profile_config(),
    execution_config=create_execution_config(),
    render_config=create_render_config("airflow_daily"),
    operator_args={"vars": {**mapping_vars(), **create_date_vars(DAILY_LOOKBACK_DAYS)}, **silver_execution_options()},
    # 전날 데이터를 KST 오전에 처리한다. GA4 확정 export가 도착할 시간을 준다.
    schedule=create_cron_schedule("0 9 * * *"),
    start_date=pendulum.datetime(2026, 7, 25, tz=SCHEDULE_TIMEZONE),
    catchup=False,
    # 같은 파티션을 수동/예약 실행이 동시에 교체하지 않게 직렬화한다.
    max_active_runs=1,
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=5),
    },
    tags=["dbt", "ga4", "silver", "gold", "daily"],
    doc_md=__doc__,
)

# Cosmos가 만든 dbt task들 앞에 날짜 검증을 세운다.
_dbt_root_tasks = list(dbt_ga4_daily.roots)

with dbt_ga4_daily:
    validate_dates = create_date_validation_task()
    # Stage only: 09시 성공이 전날 원천 도착을 의미하지 않는다.
    from dbt_ga4_silver_selection import v2_only_enabled
    if v2_only_enabled():
        from airflow.providers.standard.sensors.python import PythonSensor
        from dbt_ga4_late_runtime import stage_sources_ready
        stage_sources = PythonSensor(
            task_id="wait_for_stage_daily_sources",
            python_callable=stage_sources_ready,
            op_kwargs=create_date_vars(DAILY_LOOKBACK_DAYS),
            mode="reschedule",poke_interval=900,timeout=18*60*60,
            pool="default_pool",
        )
        stage_sources >> validate_dates
    for _root in _dbt_root_tasks:
        validate_dates >> _root

# User MERGE must finish before Event V2 partition replacement.
if 'silver__users.run' in dbt_ga4_daily.task_dict and 'silver_events_v2.run' in dbt_ga4_daily.task_dict:
    dbt_ga4_daily.get_task('silver__users.run') >> dbt_ga4_daily.get_task('silver_events_v2.run')

# Explicit runtime approval only; default checkouts do not add a Gold writer.
from dbt_ga4_gold_refresh import attach as _attach_gold_refresh
_attach_gold_refresh(dbt_ga4_daily, create_date_vars(DAILY_LOOKBACK_DAYS)['end_date'])
