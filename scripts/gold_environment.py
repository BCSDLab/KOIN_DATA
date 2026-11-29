"""Gold 실행 환경과 출력 대상을 함께 검증한다. 기본 운영 동작은 보존한다."""
import os
PRODUCTION='kap-chat'
STAGE='koin-stage-438512'
def output_project():
    project=os.environ.get('KOIN_DATA_GOLD_OUTPUT_PROJECT',PRODUCTION)
    if project not in (PRODUCTION,STAGE):raise ValueError('Unsupported Gold output project')
    return project

def validate_runtime(project):
    target=os.environ.get('DBT_TARGET')
    actual=os.environ.get('KOIN_DATA_GCP_PROJECT')
    if project==STAGE:
        if target not in ('dev','stage') or actual!=STAGE:
            raise ValueError('Stage Gold requires explicit Stage target and project')
    elif project!=PRODUCTION or (target and target!='prod') or (actual and actual!=PRODUCTION):
        raise ValueError('Production Gold environment mismatch')
    if output_project()!=project:raise ValueError('Gold output project changed during execution')
    return project
