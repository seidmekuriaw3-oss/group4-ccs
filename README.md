# Group 4 CCS warehouse

Group 4 CCS is a local PostgreSQL 16 analytical warehouse for WMS, OMS, and
DMS mock feeds. It includes staging, SCD2 dimensions, partitioned facts,
masked/analytics views, RBAC, audit logging, an idempotent ETL pipeline,
FastAPI dashboard, backup/PITR tooling, and a verification suite.

## Architecture at a glance

```text
WMS / OMS / DMS JSONL
        |
        v
Python ETL -> staging -> data quality -> warehouse dimensions/facts
                                             |
                                             v
                                analytics/masked views
                                             |
                                             v
                                  FastAPI dashboard/API
```

The database uses `ccs` for run metadata and quality records, `staging` for
source records, and `warehouse` for the star schema. PostgreSQL 16 is exposed
on loopback port `55432` by default. See [system architecture](docs/06_system_architecture.md)
and [database design](docs/01_database_design_and_erd.md).

## Quick start

Requirements: Docker with Compose v2, Python 3.13, Bash for backup/PITR scripts.

```powershell
Copy-Item .env.example .env
# Set POSTGRES_PASSWORD to a unique local development password.
docker compose up -d --build
python -m pip install -r requirements.txt
```

The migrations `001`-`007` run on a fresh data volume. Apply procedures and
analytics functions after startup:

```powershell
docker compose exec -T db sh -lc 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /opt/group4-ccs/sql/procedures/data_quality_checks.sql -f /opt/group4-ccs/sql/procedures/etl_run_batch.sql -f /opt/group4-ccs/sql/functions/analytics_functions.sql'
```

Generate clean mock feeds and run the dependency order:

```powershell
python -m etl.mocks.generate_wms --count 20 --duplicate-rate 0 --invalid-rate 0
python -m etl.mocks.generate_dms --count 1000 --duplicate-rate 0 --invalid-rate 0
python -m etl.mocks.generate_oms --count 1000 --duplicate-rate 0 --invalid-rate 0

$env:PGHOST = "127.0.0.1"
$env:PGPORT = "55432"
$env:PGDATABASE = "ccs"
$env:PGUSER = "<POSTGRES_USER from .env>"
$env:PGPASSWORD = "<POSTGRES_PASSWORD from .env>"

python -m etl.run_pipeline --source wms
python -m etl.run_pipeline --source dms --entity customers,products --pipeline-suffix dimensions
python -m etl.run_pipeline --source oms
python -m etl.run_pipeline --source dms --entity deliveries --pipeline-suffix deliveries
```

## Verification

```powershell
python -m pytest -q etl/tests dashboard/backend/tests
python -m pytest -q tests/integration tests/performance
python -m pytest -q ops/tests/test_etl_idempotency_and_dq.py ops/tests/test_pitr_recovery.py
```

The integration/performance tests build a disposable PostgreSQL 16 image with
the project Dockerfile and apply all migrations and procedures. Docker is
required. The PITR test is static unless `CCS_PITR_TEST_BACKUP` and
`RECOVERY_TARGET_TIME` are set. The RBAC SQL test is run with:

```powershell
Get-Content ops/tests/test_rbac_and_pii_masking.sql |
  docker compose exec -T db psql -v ON_ERROR_STOP=1 -U "$env:PGUSER" -d "$env:PGDATABASE"
```

CI uses only dummy local credentials and never writes secrets to the
repository. See [performance and chaos report](docs/04_performance_and_chaos_report.md).

## Documentation

- [Database design and ERD](docs/01_database_design_and_erd.md)
- [Star schema and SCD2](docs/02_star_schema_and_scd2.md)
- [Security, RBAC, and PITR runbook](docs/03_security_rbac_and_pitr_runbook.md)
- [Performance and chaos report](docs/04_performance_and_chaos_report.md)
- [Data dictionary](docs/05_data_dictionary.md)
- [System architecture](docs/06_system_architecture.md)
- [API documentation](docs/07_api_documentation.md)
- [10-minute demo and fallback](docs/08_demo_script_and_runbook.md)
- [ETL pipeline](docs/09_etl_pipeline.md)
- [Dashboard and PITR operations](docs/10_dashboard_and_pitr.md)

## Demo-day watch list

- `.env` is local-only; never paste credentials into chat or logs.
- A fresh database volume is required for migrations; existing volumes must
  be upgraded with an explicit migration plan.
- Run the clean feed order before the live demo. The default mock generators
  intentionally create invalid/duplicate rows and partial runs.
- Keep a verified base backup and required archived WAL for PITR.
- A live PITR test is opt-in and requires an existing Compose database,
  backup, and target time.
- The dashboard is read-only but needs a reporting login with an appropriate
  role; do not use the bootstrap account.