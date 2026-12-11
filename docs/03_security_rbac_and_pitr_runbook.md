# Security, RBAC, and PITR runbook

## Role model

Roles are `NOLOGIN`; a provisioned login should be granted one or more roles.
The bootstrap superuser is for development/admin only.

| Role | Access |
|---|---|
| `dba_admin` | Full schema/table/sequence access and DDL ownership |
| `etl_service` | Staging writes, ETL metadata/procedures, dimension/fact writes |
| `analyst` | Sales, delivery, and masked customer views |
| `exec_dashboard` | Sales and delivery views only |
| `ops_manager` | Delivery and masked customer views |

The RBAC migration revokes public schema/database/table privileges and grants
only the roles above. The dashboard uses a reporting login assigned to an
appropriate role. It runs read-only transactions and sets UTC.

## PII and audit controls

`warehouse.vw_customers_masked` exposes labels, masked email/phone, city,
region, and country. It does not expose raw email, phone, address, or names.
The view is security-barrier protected. Raw dimension tables are not granted
to reporting roles.

`pgaudit` logs DDL, role, and write activity. `ccs.admin_action_audit` records
DDL event-trigger metadata. `pgaudit` must be preloaded before migration 007;
the Docker image and Compose command configure `shared_preload_libraries`.

## RBAC verification

Run the SQL gate against the disposable database:

```bash
docker compose exec -T db psql -v ON_ERROR_STOP=1 \
  -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  < ops/tests/test_rbac_and_pii_masking.sql
```

The script inserts a temporary PII row, uses `SET ROLE`, verifies masking,
checks denied raw PII access, checks role separation, and rolls back.

## PITR prerequisites

- Verified base backup created by `base_backup.sh`.
- Required archived WAL segments in the configured archive volume.
- An explicit UTC target after the base backup.
- Live Compose database service for the image and WAL volume.
- `BACKUP_ROOT`, `COMPOSE_FILE`, `DB_SERVICE`, `WAL_ARCHIVE_DIR`, and
  `RESTORE_PORT` from `backup_config.conf` or environment.

## PITR procedure

```bash
RECOVERY_TARGET_TIME='2026-12-11T14:20:51Z' \
  bash ops/backup/pitr_restore.sh "$BACKUP_ROOT"/base-<timestamp>-<pid>
```

The script:

1. verifies host checksums and the PostgreSQL backup manifest;
2. copies the backup to a temporary directory inside the database container;
3. configures `restore_command`, target time, and `recovery_target_action=pause`;
4. starts a second PostgreSQL process on a loopback-only port;
5. waits for recovery to pause exactly at the target;
6. leaves restored files for inspection and never modifies live PGDATA.

Inspect the restored server:

```bash
docker compose exec -T db bash -c \
  'psql -h 127.0.0.1 -p 55439 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
   -c "SELECT pg_is_in_recovery(), pg_is_wal_replay_paused()"'
```

Use `RESTORE_PORT` if it differs from 55439. Clean up only after evidence is
captured and the restored directory has been reviewed.

## Failure handling

- Missing target or malformed timestamp: script exits before restore.
- Backup checksum/manifest failure: no restore is attempted.
- Database service not running: exit and require Compose startup.
- Recovery completes before target: exit with a log path for review.
- Timeout: restored files remain for diagnosis.