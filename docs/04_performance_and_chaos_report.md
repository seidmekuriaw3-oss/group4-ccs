# Performance and chaos report

## Verification scope

The Phase 5 suite verifies:

- integration for WMS, OMS, and DMS flows;
- ETL performance for a 500-row sales batch;
- idempotent reruns and quarantined data-quality failures;
- RBAC and PII masking;
- PITR script syntax/safety and opt-in live recovery;
- static and API unit tests.

The performance test is a CI regression gate, not a production benchmark.
The target is 500 sales rows in under 30 seconds on the GitHub-hosted runner.
The test records only elapsed time and loaded row count; it does not claim
throughput on production hardware.

At the dashboard upgrade completion, the local Python suite completed with 26 passed and
one opt-in PITR test skipped. The disposable PostgreSQL integration and
performance tests passed, and the RBAC/PII SQL gate passed separately.

## CI gates

| Gate | Evidence |
|---|---|
| Unit/API | `etl/tests`, `dashboard/backend/tests` |
| Integration | disposable PostgreSQL 16 with all migrations/procedures |
| Performance | 500-row OMS batch, `< 30s`, `rows_loaded=500` |
| Idempotency/DQ | second run loads zero rows; invalid row becomes `partial` |
| RBAC/PII | SQL role and masking assertions |
| PITR | Bash syntax/safety; opt-in live recovery |

CI uses a dummy local password and a disposable database. No repository secret
or credential is needed.

## Chaos scenarios

### Database unavailable

The ETL catches database errors and attempts to persist a failure run. The
dashboard maps operational errors to sanitized `C8-006` responses.

### Invalid or duplicate source rows

Transform validation quarantines invalid rows. Database quality checks
identify null fields, duplicate natural keys, or orphan references. A run
becomes `partial` and the watermark does not advance.

### Repeated run

The source extractor reads the stored `(ingested_at, source_record_id)`
watermark. A second run extracts zero rows and succeeds without changing the
warehouse. Fact upserts also protect business-key idempotency.

### Lost or delayed WAL

PITR is only possible with a verified base backup and every required archived
WAL segment. The restore test pauses at the target and leaves the restored
directory for inspection.

### Wrong role or PII access

Reporting roles cannot select raw dimension tables. The masked view exposes
only masked PII fields. The SQL test proves role separation and rollback.

## Operational thresholds

- ETL freshness: default stale threshold is 15 minutes.
- API date windows: default 30-day period; bounded limits.
- Performance target: 500 sales rows under 30 seconds in CI.
- PITR target: explicit UTC timestamp and a restore port from 1024-65535.

## Demo-day reliability

Before a demo:

1. run the verification suite on the same Docker host;
2. verify the database is healthy and the mock feed is clean;
3. capture the expected run IDs and row counts;
4. keep a pre-rendered dashboard screenshot and API JSON fallback;
5. keep a copy of the static RBAC/PITR evidence.