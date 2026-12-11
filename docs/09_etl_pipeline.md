# Phase 3 ETL pipeline

The local adapters consume newline-delimited JSON files emitted by the mock
generators. They use the C7 watermark tuple `(ingested_at, source_record_id)`
within one source system. The batch `run_id` is committed before processing;
staging writes, quality results, warehouse writes, and successful watermark
advancement share one transaction. A quality failure commits its quarantine
records and marks the run `partial`, without advancing the watermark.

The DMS feed contains customers, products, and deliveries because C7's data
quality checks resolve customer/product keys from DMS and delivery lines
against OMS sales. Run feeds in dependency order: WMS, DMS dimensions, OMS
sales, then DMS deliveries. The `dimensions` and `deliveries` suffixes keep
their DMS watermarks independent. Replace the JSONL adapters with live source
connectors when the upstream groups expose their interfaces; the current
adapters do not read the CCS staging extract views.

## Local setup

From the repository root in PowerShell:

```powershell
Copy-Item .env.example .env
# Set POSTGRES_PASSWORD in .env to a unique local development password.
docker compose up -d --build
python -m pip install -r requirements.txt
```

Migrations `001`–`007` run automatically only on a fresh PostgreSQL data
volume. Apply the Phase 2 procedures after the database is ready:

```powershell
docker compose exec -T db sh -lc 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /opt/group4-ccs/sql/procedures/data_quality_checks.sql -f /opt/group4-ccs/sql/procedures/etl_run_batch.sql'
```

Set host connection parameters in the current PowerShell session from the
values in `.env` (do not commit `.env`):

```powershell
$env:PGHOST = "127.0.0.1"
$env:PGPORT = "55432"
$env:PGDATABASE = "ccs"
$env:PGUSER = "<POSTGRES_USER from .env>"
$env:PGPASSWORD = "<POSTGRES_PASSWORD from .env>"
```

## Generate and run clean mock batches

The generators default to realistic duplicate, invalid, and late-row rates.
Use zero duplicate/invalid rates for a successful initial demonstration;
retaining the defaults deliberately exercises quarantine and partial-run
behavior. DMS emits a configurable 5% customer-change history by default;
set `--history-rate 0` to disable those SCD Type 2 updates.

```powershell
python -m etl.mocks.generate_wms --count 20 --duplicate-rate 0 --invalid-rate 0
python -m etl.mocks.generate_dms --count 1000 --duplicate-rate 0 --invalid-rate 0
python -m etl.mocks.generate_oms --count 1000 --duplicate-rate 0 --invalid-rate 0

python -m etl.run_pipeline --source wms
python -m etl.run_pipeline --source dms --entity customers,products --pipeline-suffix dimensions
python -m etl.run_pipeline --source oms
python -m etl.run_pipeline --source dms --entity deliveries --pipeline-suffix deliveries
python -m pytest etl/tests -q
```

Use `ETL_SOURCE_WMS_FILE`, `ETL_SOURCE_OMS_FILE`, and `ETL_SOURCE_DMS_FILE`
to point the pipeline at alternate JSONL locations. Configure the database
connection with `CCS_DATABASE_URL`, or with `PGHOST`, `PGPORT`, `PGDATABASE`,
`PGUSER`, and `PGPASSWORD`. Do not put credentials in the mock data or logs.
