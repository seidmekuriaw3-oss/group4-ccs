# System architecture

## Components

```text
JSONL source feeds
  -> extract (watermark-aware)
  -> transform/validate
  -> staging upserts
  -> database quality checks
  -> SCD2 dimensions/facts
  -> analytics/masked views
  -> FastAPI / static dashboard

PostgreSQL 16
  -> pg_stat_statements, pgaudit
  -> archived WAL
  -> base backup / isolated PITR
```

## Runtime boundaries

- The current source adapters read JSONL files from `data/mock` or configured
  `ETL_SOURCE_*_FILE` paths.
- The ETL uses `CCS_DATABASE_URL` or standard `PG*` variables.
- The dashboard uses `CCS_DATABASE_URL` or `DASHBOARD_DB_USER`/
  `DASHBOARD_DB_PASSWORD` plus `PGHOST`, `PGPORT`, and `PGDATABASE`.
- Docker Compose publishes PostgreSQL only on `127.0.0.1`.
- The dashboard service is a separate read-only reporting boundary.

## Transaction and control flow

The pipeline creates a run record, reads the previous watermark, extracts
rows, transforms them, writes staging, runs database quality checks, loads
warehouse objects, and completes the run. Staging, quality, warehouse, and
successful watermark advancement occur in one database transaction.

Quality failures commit quarantine records and mark the run `partial`.
The watermark remains unchanged. The pipeline raises `QualityFailure`.

## Deployment

Docker builds PostgreSQL 16 with pgaudit. Compose mounts migrations and
procedures, configures archived WAL, and sets UTC. The database container
uses `wal_level=replica`, `archive_mode=on`, and a local WAL archive volume.
The archive volume is not an off-host backup.

## Reliability and observability

- `etl_run_log` provides status, counts, errors, and trace IDs.
- `data_quality_log` and rejected rows provide validation evidence.
- `get_pipeline_health()` reports freshness without exposing watermark JSON.
- `pg_stat_statements` and pgaudit provide database-level observability.
- API errors use sanitized C8/C7 contract codes and request IDs.

## Security boundaries

- Public schema/database privileges are revoked.
- `dba_admin` owns schemas and objects.
- `etl_service` has only ETL-required write access.
- Reporting roles select views only.
- Dashboard queries use read-only transactions.
- The masked customer view is the only customer endpoint.