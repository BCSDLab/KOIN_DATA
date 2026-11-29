"""Gold contract 2026-11-06. No credentials, local paths, or production writes."""

USER_COLUMNS = [
    ('event_dt', 'DATE'), ('user_pseudo_id', 'STRING'), ('user_id', 'STRING'),
    ('gender', 'STRING'), ('major', 'STRING'), ('entry_year', 'INT64'), ('user_type', 'STRING'),
    ('is_deleted', 'BOOL'), ('is_mysql_mapped', 'BOOL'),
    ('platform_dominant', 'STRING'), ('device_category_dominant', 'STRING'), ('device_os_dominant', 'STRING'),
    ('event_cnt_day', 'INT64'), ('entry_event_cnt_day', 'INT64'), ('core_action_cnt_day', 'INT64'),
    ('session_cnt_day', 'INT64'), ('engagement_msec_day', 'INT64'), ('is_multi_session_user', 'INT64'),
    ('first_seen_dt', 'DATE'), ('first_signup_dt', 'DATE'), ('is_new_user', 'INT64'),
    ('is_new_signup', 'INT64'), ('had_entry_prev_day', 'INT64'),
    ('is_signup_retained_d1', 'INT64'), ('is_signup_retained_d7', 'INT64'),
    ('is_signup_retained_d14', 'INT64'), ('is_signup_retained_d30', 'INT64'),
    ('used_shop_flg', 'INT64'), ('used_cafeteria_flg', 'INT64'), ('used_bus_flg', 'INT64'),
    ('used_board_flg', 'INT64'), ('used_facility_flg', 'INT64'), ('used_timetable_flg', 'INT64'),
    ('used_account_flg', 'INT64'), ('is_active_entry', 'INT64'), ('is_active_any_event', 'INT64'),
    ('has_core_action', 'INT64'), ('used_main_flg', 'INT64'),
    ('event_complete_start_dt', 'DATE'), ('event_complete_dt', 'DATE'),
    ('user_snapshot_at', 'TIMESTAMP'), ('build_id', 'STRING'), ('computed_at', 'TIMESTAMP'),
    ('funnel_session_facts', 'ARRAY<STRUCT<funnel_id STRING, funnel_version STRING, session_key STRING, '
     'anchor_dt DATE, is_complete BOOL, max_step_reached INT64, total_steps INT64, '
     'step_reached_at ARRAY<TIMESTAMP>>>'),
]
METRIC_COLUMNS = [
    ('metric_row_id', 'STRING'), ('metric_type', 'STRING'), ('metric_dt', 'DATE'),
    ('service_name', 'STRING'), ('period_n', 'INT64'), ('window_start_dt', 'DATE'), ('window_end_dt', 'DATE'),
    ('gender', 'STRING'), ('major', 'STRING'), ('entry_year', 'INT64'), ('user_type', 'STRING'),
    ('cohort_user_segment', 'STRING'), ('denominator_users', 'INT64'), ('numerator_users', 'INT64'),
    ('is_complete', 'BOOL'), ('event_complete_start_dt', 'DATE'), ('event_complete_dt', 'DATE'),
    ('user_snapshot_at', 'TIMESTAMP'), ('build_id', 'STRING'), ('computed_at', 'TIMESTAMP'),
]
TABLES = {
    'mart_kpi_user_daily': (USER_COLUMNS, 'event_dt', ['user_pseudo_id', 'user_id']),
    'mart_service_metrics_daily': (METRIC_COLUMNS, 'metric_dt', ['metric_type', 'service_name', 'major', 'entry_year']),
}


def schema_sql():
    """Create missing empty relations only. Never replace existing data."""
    statements = []
    for name, (columns, partition, clusters) in TABLES.items():
        fields = ',\n  '.join(f'{key} {dtype}' for key, dtype in columns)
        statements.append(
            f'CREATE TABLE IF NOT EXISTS `koin-stage-438512.gold.{name}` (\n  {fields}\n)\n'
            f'PARTITION BY {partition}\nCLUSTER BY {", ".join(clusters)}\n'
            "OPTIONS(description='Gold candidate schema; final storage contract and data validation are checked separately');"
        )
    return '\n\n'.join(statements) + '\n'


if __name__ == '__main__':
    print(schema_sql())

# 두 테이블 전환은 명시적 이행 후에만 활성화한다. 이전 기본 후보의 호환 계약은 유지하며 현행 공개 구조는 45/20이다.
SERVICE_ACTIVITY_FIELDS = [
    ('reporting_service_key','STRING'), ('service_label','STRING'),
    ('event_cnt_day','INT64'), ('entry_event_cnt_day','INT64'), ('core_action_cnt_day','INT64'),
    ('session_cnt_day','INT64'), ('engagement_msec_day','INT64'),
    ('logical_service_names','ARRAY<STRING>'), ('platform_dominant','STRING'),
    ('first_service_observed_dt','DATE'), ('first_service_history_verified','BOOL'),
    ('service_user_segment','STRING'), ('coverage_verified','BOOL'),
    ('history_start_dt','DATE'), ('history_end_dt','DATE'), ('logging_spec_revision','STRING'),
]
SERVICE_ACTIVITY_TYPE = 'ARRAY<STRUCT<' + ', '.join(n+' '+t for n,t in SERVICE_ACTIVITY_FIELDS) + '>>'
PLATFORM_SERVICE_TYPE = 'ARRAY<STRUCT<reporting_service_key STRING, event_cnt_day INT64, entry_event_cnt_day INT64, core_action_cnt_day INT64, session_cnt_day INT64, engagement_msec_day INT64>>'
PLATFORM_ACTIVITY_FIELDS = [
    ('platform','STRING'),('event_cnt_day','INT64'),('entry_event_cnt_day','INT64'),('core_action_cnt_day','INT64'),
    ('session_cnt_day','INT64'),('engagement_msec_day','INT64'),('session_keys','ARRAY<STRING>'),('services',PLATFORM_SERVICE_TYPE),
]
PLATFORM_ACTIVITY_TYPE = 'ARRAY<STRUCT<' + ', '.join(n+' '+t for n,t in PLATFORM_ACTIVITY_FIELDS) + '>>'
TWO_TABLE_USER_COLUMNS = USER_COLUMNS + [('service_activity', SERVICE_ACTIVITY_TYPE),('platform_activity', PLATFORM_ACTIVITY_TYPE)]

def tables_for_layout(layout='four_table_v1'):
    if layout not in ('four_table_v1','two_table_v1'):
        raise ValueError('Unknown Gold storage layout')
    return {name: ((TWO_TABLE_USER_COLUMNS if layout=='two_table_v1' and name=='mart_kpi_user_daily' else columns), partition, clusters)
            for name,(columns,partition,clusters) in TABLES.items()}
