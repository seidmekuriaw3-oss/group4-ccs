# Dashboard and PITR operations

## Analytics API and dashboard

The FastAPI application serves the dashboard and read-only API from one origin.
It connects with `CCS_DATABASE_URL` or `DASHBOARD_DB_USER` /
`DASHBOARD_DB_PASSWORD` and the standard `PGHOST`, `PGPORT`, `PGDATABASE`
environment variables. The service loads `.env` without overriding values
already present in the process environment. Use a login assigned only the
appropriate reporting role; do not use the bootstrap superuser in production.

| Endpoint | Purpose |
|---|---|
| `GET /api/analytics/overview` | KPI and ETL health overview |
| `GET /api/analytics/customers?limit=10` | Masked customer view only |
| `GET /api/analytics/customers/{customer_key}/history` | Masked SCD2 version metadata only |
| `GET /api/sales/summary` | Date-filtered daily sales aggregates |
| `GET /api/deliveries/summary` | Date-filtered delivery aggregates |
| `GET /api/health/live` | Process liveness (no database call) |
| `GET /api/health` | Database readiness and sanitized pipeline freshness |
| `GET /api/health/pipelines?stale_after_minutes=15` | ETL status without watermark values |
| `GET /api/metrics` | Sales and delivery KPI totals by currency |

Summary and metric endpoints accept ISO dates as `start_date` and `end_date`.
The sales and deliveries summary endpoints also accept `currency_code` and a
bounded `limit`. API database connections are read-only and use UTC. Analytics
is sourced from warehouse views; no endpoint reads raw customer, staging, or
fact rows. The customer endpoint only selects
`warehouse.vw_customers_masked`.

Run locally from the repository root in PowerShell:

```powershell
python -m pip install -r requirements.txt
$env:DASHBOARD_DB_USER = Read-Host "Reporting database login"
$securePassword = Read-Host "Reporting database password" -AsSecureString
$env:DASHBOARD_DB_PASSWORD = [System.Net.NetworkCredential]::new("", $securePassword).Password
$env:PGPORT = (Select-String '^POSTGRES_PORT=' .env).Line -replace '^POSTGRES_PORT=', ''
python -m uvicorn dashboard.backend.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/`. API documentation is at
`http://127.0.0.1:8000/docs`. To verify API tests, run:

```powershell
python -m pytest dashboard\backend\tests -q
```

## Executive dashboard and local demo login

The dashboard has a sidebar for Overview, Sales & Deliveries, Customers, and
ETL & Quality. It includes 7D/30D/All presets, dark/light themes, manual
refresh, Canvas charts with hover details and click filtering, sortable
paginated tables, table search with `/`, CSV export, and print/report output.
All charts use local Canvas drawing and have no external network dependency.

Authentication is optional and intended for local/demo use. Copy `.env.example`
to `.env`, set a unique `DASHBOARD_AUTH_SECRET`, and replace the local demo
password. The example login is `demo` with
`change-me-local-demo-only`; this is not a production credential.

The login creates an HttpOnly session cookie and also returns a bearer token
for API/tool use. Logout clears the cookie. The frontend calls `/api/auth/me`
on load and shows the active user and role badge.

The customer history endpoint uses a security-definer metadata-only database
function. It returns `customer_key`, `effective_from`, `effective_to`, and
`is_current`; it never returns raw customer contact fields.

The ETL & Quality view reads `/api/health/pipelines` and
`/api/health/runs?limit=20`. The runs endpoint uses a security-definer database
function that exposes only safe status/count metadata. It does not expose
watermark JSON, raw payloads, or PII. `seed_data` is explicitly labeled as a
seed-only control run with no source watermark.

For local development, set `DASHBOARD_DB_USER` and `DASHBOARD_DB_PASSWORD` in
the process environment or a local, untracked `.env`. Create a reporting login
and grant only the needed role membership using your approved credential
provisioning procedure. The Compose bootstrap account is for development and
administration, not dashboard deployment.

## Base backup and verification

The scripts expect Bash, Docker Compose v2, and the project `.env`. The base
backup uses `pg_basebackup --wal-method=stream`, then validates the manifest
inside the PostgreSQL 16 container and writes a host-side SHA-256 manifest.
Each backup directory stores PostgreSQL's untouched backup files under
`pgdata/`; metadata and checksums stay outside that directory so
`pg_verifybackup` can validate the original manifest.
Configure `BACKUP_ROOT` in the environment or `ops/backup/backup_config.conf`.
The default is `$HOME/group4-ccs-backups`.

From Git Bash or WSL at the repository root:

```bash
export BACKUP_ROOT="$HOME/group4-ccs-backups"
bash ops/backup/base_backup.sh
bash ops/backup/backup_verify.sh "$BACKUP_ROOT"/base-<timestamp>-<pid>
```

Use the exact backup directory printed by `base_backup.sh`. Keep a second copy
of backups and the required archived WAL segments on separate durable storage;
the Compose `wal_archive` volume is local and is not an off-host backup.

## Isolated point-in-time recovery test

PITR requires a verified base backup plus every WAL segment up to the requested
target in the configured archive volume. Supply a UTC ISO-8601 target time.
The restore script verifies the backup, copies it into a separate temporary
directory inside the database container, configures the archived-WAL
`restore_command`, and starts a second PostgreSQL process on
`RESTORE_PORT` (default `55439`). It pauses recovery at the target for
inspection. It never writes into `/var/lib/postgresql/data` or replaces the
live Compose database. Keep the restored directory and inspect it before
cleaning up.

```bash
RECOVERY_TARGET_TIME='2026-12-11T14:20:51Z' \
  bash ops/backup/pitr_restore.sh "$BACKUP_ROOT"/base-<timestamp>-<pid>
```

The timestamp is illustrative; replace it with a target after the selected base
backup for which the required WAL is present in the archive.

The restored test server is bound to loopback inside the database container,
not published on the host. Connect from inside the container for inspection;
replace `55439` if `RESTORE_PORT` was changed:

```bash
docker compose exec -T db bash -c \
  'psql -h 127.0.0.1 -p 55439 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT pg_is_in_recovery(), pg_last_xact_replay_timestamp()"'
```

Select an unused `RESTORE_PORT` if that port is occupied by another container
process. Do not remove the temporary restore directory until the recovery test
and evidence capture are complete.

## Monitoring

Run the PostgreSQL archiver, replication, ETL freshness, data-quality, and
default-partition checks with:

```bash
docker compose exec -T db bash -c \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < ops/monitoring/health_and_lag_checks.sql
```

`pg_stat_replication` is empty when no standby is configured; archive counters
should be monitored for increasing failures, and ETL health is reported without
exposing JSON watermark values.
