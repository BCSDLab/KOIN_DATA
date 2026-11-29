# KOIN_DATA

GA4 데이터를 Airflow, dbt, BigQuery, Superset으로 처리하고 시각화하기 위한 데이터 파이프라인 프로젝트입니다.

## Overview

이 프로젝트는 Docker Compose 기반으로 실행됩니다.

```text
GA4 data
-> BigQuery raw data
-> Airflow orchestration
-> dbt bronze/silver/gold modeling
-> Superset dashboards
```

운영 환경에서는 AWS Lightsail 서버에 배포합니다.
Tailscale은 동아리원 전체 대시보드 조회용이 아니라, 운영진의 SSH 접속과 서버 관리를 위한 접근 수단입니다.

```text
운영진
-> Tailscale
-> Lightsail SSH 접속
-> Docker / Airflow / Superset / Postgres 관리

동아리원
-> 브라우저
-> Superset HTTPS 주소 접속
```

## Architecture

```text
Browser
-> https://superset.bcsdlab.com
-> Caddy reverse proxy
-> Superset:8088
-> BigQuery / Postgres
```

현재 DNS 연결 전에는 운영진이 SSH 터널로 Superset을 확인합니다.

```bash
ssh -L 8089:127.0.0.1:8088 ubuntu@100.80.218.102
```

터널을 열어둔 상태에서 브라우저로 접속합니다.

```text
http://127.0.0.1:8089
```

## Services

| Service | Purpose | Exposure |
| --- | --- | --- |
| Caddy | HTTPS reverse proxy | Public 80/443 |
| Superset | Dashboard web app | Host localhost only |
| Airflow webserver | DAG/API management | Host localhost only |
| Airflow scheduler | DAG scheduling | Docker network |
| Postgres | Airflow/Superset metadata DB | Docker network |
| dbt | Data modeling commands | Run on demand |

## Ports

| Port | Service | Production exposure |
| --- | --- | --- |
| 80 | Caddy HTTP | Public |
| 443 | Caddy HTTPS | Public |
| 8088 | Superset | Not public |
| 8080 | Airflow | Not public |
| 5432 | Postgres | Not public |

Superset and Airflow are bound to `127.0.0.1` on the server.
Postgres is only reachable inside the Docker Compose network.

## Directory Structure

```text
KOIN_DATA/
  README.md
  .env.example
  docker-compose.yml

  airflow/
    dags/
    logs/
    plugins/

  dbt/

  docker/
    airflow/
    caddy/
    postgres/
    superset/

  docs/
    architecture.md
    deploy-lightsail.md
    docker-compose.md
    operations.md

  scripts/
    backup_postgres.sh
    init_airflow.sh

  secrets/
```

## Local or Server Setup

Create the environment file.

```bash
cp .env.example .env
```

Update the required values in `.env`.

```env
KOIN_DATA_SUPERSET_DOMAIN=superset.bcsdlab.com
KOIN_DATA_POSTGRES_PASSWORD=replace-with-strong-password
SUPERSET_SECRET_KEY=replace-with-strong-secret
AIRFLOW__WEBSERVER__SECRET_KEY=replace-with-strong-secret
SUPERSET_ADMIN_PASSWORD=replace-with-strong-password
```

Start the stack.

```bash
docker compose up -d --build
```

Initialize Airflow metadata DB if needed.

```bash
./scripts/init_airflow.sh
```

Check service status.

```bash
docker compose ps
```

## Lightsail Deployment

The project is deployed on the Lightsail server under:

```text
/home/ubuntu/KOIN_DATA
```

Server access:

```bash
ssh ubuntu@100.80.218.102
```

Production DNS should point to the Lightsail public IP.

```text
superset.bcsdlab.com -> 3.39.229.133
```

After DNS is connected, Caddy automatically issues and renews HTTPS certificates.

More details:

```text
docs/deploy-lightsail.md
docs/operations.md
```

## Useful Commands

```bash
docker compose ps
docker compose logs -f caddy
docker compose logs -f superset
docker compose logs -f airflow-webserver
docker compose run --rm dbt debug
docker compose run --rm dbt run
./scripts/backup_postgres.sh
```

## Security Notes

- Do not commit `.env`.
- Do not commit files in `secrets/`.
- Do not expose Superset `8088` directly to the internet.
- Do not expose Airflow `8080` directly to the internet.
- Do not expose Postgres `5432` directly to the internet.
- Give club members viewer-level Superset permissions only.
- Use Public Dashboard only for data that can be visible to anyone.

### Production Silver V2/User rollout

Production uses `KOIN_DATA_SILVER_PROD_MODE=v2_only` after both new models have
been initialized and validated against `kap-chat.analytics_432041405`.
`KOIN_DATA_SILVER_V2_ONLY` remains false. Explicit source-contract JSON and
`KOIN_DATA_SILVER_PROD_BOOTSTRAP_EVIDENCE` are required; see `.env.example`.
Daily and monthly select only `silver_events_v2` and `silver__users`.
The legacy `silver_events` table has been retired; its historical Airflow runs remain.
Crons and date windows remain unchanged. All dbt tasks use the one-slot
`koin_prod_silver_writes` pool, including manual runs. Pause both DAGs and wait
for in-flight tasks before any direct SQL repair; the pool does not lock CLI jobs.

Deploy an isolated release with `docker-compose.silver-production.yml`, setting
absolute `KOIN_DATA_SILVER_RELEASE_DIR` and `KOIN_DATA_SILVER_RELEASE_ENV` paths.
Retain the live base Compose file, `.env`, credentials, auth file and metadata.
Create the pool, validate Compose and DAG imports, then enable schedules after a
real daily run succeeds. The overlay also runs the Airflow 3 DAG processor and
triggerer. Record the prior DAG states and container configuration before rollout.
Rollback: pause the two DAGs, wait for writes to finish, recreate only the Airflow
services using the saved base configuration, stop overlay-only processor/triggerer
services, then restore prior DAG pause states. Preserve the new tables and evidence.
Do not change legacy consumers or enable new logging/Gold flags during this rollout.

운영 Gold의 자동 갱신·실패 처리·미검증 지표 정책은 [Gold 자동 갱신](docs/gold_auto_refresh.md)을 참고합니다.

현행 서비스 관측과 홈 진입 분류는 [서비스 관측 Gold](docs/gold_service_scope.md)를 참고합니다.

현행 Gold는 사용자 46열·집계 20열의 물리 테이블 2개와 조회 뷰 4개입니다. Stage·Production 모두 `two_table_v1`으로 전환됐으며 사용자 테이블의 `service_activity`·`platform_activity` 배열에 서비스와 실제 플랫폼별 활동을 저장합니다. [플랫폼 필터 검증](docs/gold_platform_filters.md)에 집계 기준과 반영 결과를 정리했습니다. [Gold 두 테이블 통합](docs/gold_two_table_migration.md)에 현재 계약과 이행 이력을 정리했습니다. 공식 퍼널·리텐션 검증 대기 정책은 유지합니다.

매일09시 Silver 검사 뒤 같은 DAG의 Gold 완료를 확인하는 운영 연결과 입력 대기·기존 Job 처리 정책은 [Gold 자동 갱신](docs/gold_auto_refresh.md)에 설명되어 있습니다. 운영 연결은 반영됐으며, 새 코드의 첫 예약 실행 완료는 배포 후 별도로 확인합니다.
