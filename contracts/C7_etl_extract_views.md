# C7 — ETL Extract Views

## Contract identity and versioning

| Field | Value |
|---|---|
| Contract | C7 |
| Version | 1.0.0 |
| Status | Active |
| Provider | CCS PostgreSQL database, `staging` schema |
| Consumer | ETL service |
| Compatibility | Semantic versioning |

The version is part of each view name (`vw_etl_<entity>_v1`). A patch release
clarifies behavior without changing columns; a minor release may add nullable
columns at the end; a breaking change requires new `_v2` views and a major
contract version. Consumers must select named columns rather than `*`. Version
1 views remain available for at least one release cycle after a successor is
published.

## Interface

All views are read-only SQL relations. They expose staged records in
`staging.stg_*`, with one view row per staged source record (one row per order
line for sales). Results have no implicit ordering. Use
`ORDER BY ingested_at, source_system, source_record_id`; do not rely on row
order or use `OFFSET` pagination.

Every view contains these common fields:

| Column | PostgreSQL type | Required | Meaning |
|---|---|---:|---|
| `source_system` | `text` | yes | `dms`, `oms`, or `wms` |
| `source_record_id` | `text` | yes | Stable source event/entity identifier |
| `ingested_at` | `timestamptz` | yes | Database ingestion instant, UTC |
| `etl_run_id` | `uuid` | no | Ingesting ETL run, if known |
| `source_payload` | `jsonb` | yes | Original source record for traceability |

Entity-specific columns:

| View | Entity columns |
|---|---|
| `staging.vw_etl_customers_v1` | `customer_id text`, `first_name text`, `last_name text`, `email text`, `phone text`, `street_address text`, `city text`, `region text`, `postal_code text`, `country text` |
| `staging.vw_etl_products_v1` | `product_id text`, `sku text`, `product_name text`, `category text`, `unit_price numeric(12,2)` |
| `staging.vw_etl_warehouses_v1` | `warehouse_id text`, `warehouse_name text`, `street_address text`, `city text`, `region text`, `postal_code text`, `country text` |
| `staging.vw_etl_sales_v1` | `order_id text`, `order_line_id text`, `customer_id text`, `product_id text`, `warehouse_id text`, `order_ts timestamptz`, `quantity integer`, `unit_price numeric(12,2)`, `discount_amount numeric(12,2)`, `currency_code char(3)` |
| `staging.vw_etl_deliveries_v1` | `delivery_id text`, `order_id text`, `order_line_id text`, `attempt_no integer`, `carrier text`, `delivery_status text`, `shipped_at timestamptz`, `delivered_at timestamptz`, `delivery_fee numeric(12,2)`, `currency_code char(3)` |

`numeric(12,2)` values are exact decimal amounts. Timestamps must be
timezone-aware instants; clients should serialize them as ISO 8601 with `Z` or
an explicit offset. The PostgreSQL session timezone is UTC. Monetary amounts
must not be aggregated across differing `currency_code` values without an
explicit conversion.

## Incremental extraction and consistency

Compose mounts `sql/migrations/` into PostgreSQL's initialization directory.
The image entrypoint applies these scripts only when it initializes an empty
data volume; changing an already-applied script does not migrate an existing
database. Apply subsequent migrations through the controlled deployment
process, in numeric order, and do not edit migrations already applied.

1. Start a read-only `REPEATABLE READ` transaction for a consistent batch.
2. Read rows newer than the committed watermark using the tuple
   `(ingested_at, source_system, source_record_id)`, with a deterministic
   tie-breaker. Include the prior watermark row if needed to avoid gaps at a
   timestamp boundary.
3. Persist target rows idempotently using the source natural key.
4. Commit the new watermark only after target writes and quality checks
   succeed. Record the attempt in `ccs.etl_run_log`; do not advance a watermark
   on failure or partial completion.

The watermark is scoped by pipeline and source in `ccs.etl_watermark`. Initial
loads may read the full view. Extraction clients must not update staging rows
   or use the extract views as an ingestion interface.

   For referential checks, customer and product natural keys resolve against the
   `dms` staging feeds, warehouse keys against `wms`, and delivery order lines
   against `oms` sales. `run_data_quality_checks` reconciles its expected count
   against the total number of rows assigned to the run across all five staging
   tables, not only one source view.

Only one queued/running batch may exist per pipeline and source. A crashed
worker leaves its run visible and must be reconciled/failed by an operator
before a new run is started; retry an interrupted run with its original
`run_id` only after confirming its target writes are safe to replay.
The database API is `ccs.begin_etl_run`, `ccs.run_data_quality_checks`,
`ccs.complete_etl_run`, and `ccs.fail_etl_run`. A successful completion and
its watermark update must run in the same transaction as the target writes.
`complete_etl_run` rejects a regressing watermark, unresolved error/critical
quality findings, and any quarantined rows. A failed or partial run never
advances the watermark; retry terminal runs with a new run ID.
Re-running the DQ procedure replaces results for its built-in checks, including
removing resolved quarantine rows; manually quarantined rows remain until
explicitly resolved by an authorized workflow.

The seeded `warehouse.dim_time` calendar covers 1900-01-01 through
2100-12-31. Extend that dimension before loading facts outside this range.
Fact tables have annual partitions for 2018-2035 and a default partition for
other dates; monitor default-partition growth and migrate rows before adding
overlapping future partitions.

## SLA targets

These are project service targets measured on the reference deployment, not
guarantees for an unbounded dataset or undersized host:

* Incremental data is queryable from the views within 5 minutes of being
  committed to staging.
* Extract-view query latency is p95 at or below 30 seconds for a batch of up to
  100,000 rows with a watermark predicate.
* A successful batch commits its watermark and run-log result atomically with
  its target load; failed/partial batches never report success.
* All timestamps and run-log events are retained with timezone-aware UTC
  semantics.

## Error codes

The ETL adapter maps database failures to these stable C7 codes. SQLSTATE is
included for diagnosis and is not itself the contract code.

| C7 code | Condition | Expected action |
|---|---|---|
| `C7-001` | Permission denied (`42501`) | Stop; provision the `etl_service` group to the intended login |
| `C7-002` | View missing or wrong version (`42P01`) | Stop; deploy the matching migration/contract version |
| `C7-003` | Query canceled or timeout (`57014`) | Retry with bounded backoff; retain the old watermark |
| `C7-004` | Connection unavailable (`08xxx`) | Retry with bounded backoff; do not mark the batch successful |
| `C7-005` | Invalid row violates a constraint (`22xxx`) | Quarantine the row, write `ccs.data_quality_log`, and continue only if policy permits |
| `C7-006` | Serialization failure (`40001`) or duplicate source key (`23505`) | Retry `40001` with bounded backoff; reconcile/quarantine `23505` unless it is a verified idempotent replay |

## Sample row and batch result

Example row from `vw_etl_sales_v1`:

```json
{
  "source_system": "oms",
  "source_record_id": "order-9001:1",
  "ingested_at": "2026-12-11T09:00:00Z",
  "etl_run_id": "6f3a5a2e-60d7-4e31-b471-938ab19d7437",
  "order_id": "order-9001",
  "order_line_id": "1",
  "customer_id": "customer-42",
  "product_id": "sku-100",
  "warehouse_id": "wh-01",
  "order_ts": "2026-12-11T08:55:00Z",
  "quantity": 2,
  "unit_price": 19.95,
  "discount_amount": 0.00,
  "currency_code": "USD",
  "source_payload": {"order_status": "paid"}
}
```

Batch result shape for an ETL/API adapter:

```json
{
  "contract": "C7",
  "version": "1.0.0",
  "run_id": "6f3a5a2e-60d7-4e31-b471-938ab19d7437",
  "source_system": "oms",
  "status": "succeeded",
  "rows_extracted": 1,
  "watermark": {
    "ingested_at": "2026-12-11T09:00:00Z",
    "source_system": "oms",
    "source_record_id": "order-9001:1"
  },
  "completed_at": "2026-12-11T09:00:04Z"
}
```