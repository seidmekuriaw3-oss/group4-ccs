# 10-minute demo script and runbook

## Before the demo

Prepare a clean database and feed:

```powershell
docker compose up -d --build
python -m etl.mocks.generate_wms --count 20 --duplicate-rate 0 --invalid-rate 0
python -m etl.mocks.generate_dms --count 1000 --duplicate-rate 0 --invalid-rate 0
python -m etl.mocks.generate_oms --count 1000 --duplicate-rate 0 --invalid-rate 0
```

Run the ETL in dependency order. Keep the terminal visible and avoid
credential text in the command history:

```powershell
python -m etl.run_pipeline --source wms
python -m etl.run_pipeline --source dms --entity customers,products --pipeline-suffix dimensions
python -m etl.run_pipeline --source oms
python -m etl.run_pipeline --source dms --entity deliveries --pipeline-suffix deliveries
```

Start the dashboard with a reporting login. Confirm `/api/health/live`,
`/api/health`, `/api/analytics/customers`, and `/api/metrics` in a browser.
Use the local demo login from `.env`; never display the password on screen.

## 10-minute live runbook

| Minute | Action | Evidence |
|---|---|---|
| 0-1 | State the architecture and data flow | [architecture](06_system_architecture.md) |
| 1-2 | Show PostgreSQL 16, schemas, partitions, and views | `\dn`, `\d+ warehouse.fact_sales` |
| 2-4 | Run WMS then DMS dimensions | staging and dimension row counts |
| 4-6 | Run OMS sales and DMS deliveries | fact counts and net amount |
| 6-7 | Show dashboard and masked customer endpoint | no raw PII fields |
| 7-8 | Show theme, presets, charts, search, and CSV export | zero external dependencies |
| 8-9 | Repeat OMS run and show ETL & Quality view | second run loads zero rows |
| 9-10 | Show RBAC/PITR evidence and close | SQL gate, backup manifest, restore pause |

Keep the live demo to the first six minutes if the host is slow.

## Exact demo queries

```sql
SELECT source_system, status, rows_extracted, rows_loaded
FROM ccs.etl_run_log
ORDER BY started_at DESC LIMIT 10;

SELECT count(*) FROM warehouse.fact_sales;
SELECT count(*) FROM warehouse.fact_deliveries;

SELECT customer_key, email_masked, phone_masked
FROM warehouse.vw_customers_masked
LIMIT 5;
```

## Fallback plan

If Docker or the database is unavailable:

1. show the static test collection and CI workflow;
2. show the pre-captured dashboard screenshot and API JSON;
3. show `pytest` unit/API results;
4. show the RBAC SQL test and PITR script safety evidence;
5. explain the live steps without executing them.

If the ETL is slow:

- run only WMS and one OMS sale;
- show the existing preloaded warehouse instead of generating 1000 rows;
- omit the invalid-row chaos step.

If the dashboard is unavailable:

- query `warehouse.vw_sales_daily` and `vw_customers_masked` directly;
- show `/api/health/live` only if FastAPI is still running;
- use the captured API response.

## Demo-day checklist

- [ ] `.env` exists and password is not displayed.
- [ ] PostgreSQL is healthy on port 55432.
- [ ] Procedures and analytics functions are applied.
- [ ] Clean feed files are prepared.
- [ ] Reporting login is provisioned.
- [ ] Base backup and required WAL are present if PITR is shown.
- [ ] Captured screenshots and JSON are available.
- [ ] CI workflow and test output are open in a second window.