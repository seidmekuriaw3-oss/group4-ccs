# Star schema and SCD2

## Grain

- `fact_sales`: one row per source order line on its sale date.
- `fact_deliveries`: one row per delivery attempt on its delivery date.

The facts reference `dim_time`, `dim_customer`, `dim_product`, and
`dim_warehouse`. Facts are partitioned by date. The partition key is
`sale_date` or `delivery_date`, and the corresponding `time_key` must match
the date's `YYYYMMDD` integer.

## Dimensions

| Dimension | Natural key | Tracked attributes |
|---|---|---|
| `dim_customer` | source system + source customer ID | name, email, phone, address, city, region, postal code, country |
| `dim_product` | source system + source product ID | SKU, name, category |
| `dim_warehouse` | source system + source warehouse ID | name and address fields |
| `dim_time` | date key | calendar attributes and weekend flag |

Unknown rows use key `0` in the dimensions and `dim_time` key `0`.

## SCD2 behavior

The ETL compares incoming tracked fields with the current dimension version:

- unchanged: reuse the current key;
- stale: ignore an event whose `source_updated_at` is not later than the
  current effective-from timestamp;
- new_version: close the current version and insert a new version.

The new version uses the event timestamp as `effective_from`. The prior version
gets `effective_to=event timestamp` and `is_current=false`. The new version
uses `effective_to=infinity` and `is_current=true`.

The database enforces:

- `effective_from < effective_to`;
- `is_current` is true only for an infinite effective-to;
- no overlapping ranges for a source natural key;
- only one current row per source natural key.

The ETL uses `source_updated_at` where available and `ingested_at` otherwise.
The loader looks up a historical key for facts by event time, so facts can
reference the version valid at the event timestamp.

## Fact loading

Sales:

1. Resolve customer/product/warehouse keys at `order_ts`.
2. Compute gross and net amounts.
3. Insert/upsert by `(sale_date, order_id, order_line_id)`.

Deliveries:

1. Resolve the event date from delivered, shipped, source-update, or ingestion
   timestamp.
2. Copy customer/product/warehouse keys from the latest matching sale fact.
3. Insert/upsert by `(delivery_date, delivery_id, attempt_no)`.

The fact loader is idempotent for business keys. Re-running an extracted
batch with the same watermark is a no-op because the watermark advances after
a successful run.