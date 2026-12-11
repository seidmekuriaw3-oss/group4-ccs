# Data dictionary

## Control tables

### `ccs.etl_run_log`

| Column | Type | Notes |
|---|---|---|
| `run_id` | uuid | primary key |
| `pipeline_name` | text | pipeline plus optional suffix |
| `source_system` | text | `dms`, `oms`, or `wms` |
| `status` | text | queued/running/succeeded/failed/partial |
| `started_at`, `finished_at` | timestamptz | terminal runs require finish |
| `rows_extracted`, `rows_loaded` | bigint | non-negative counts |
| `error_code`, `error_detail` | text | failure details |
| `trace_id` | text | correlation identifier |

### `ccs.etl_watermark`

`pipeline_name + source_system` is the primary key. `watermark_value` contains
`ingested_at`, `source_system`, and `source_record_id`. It references the last
successful run.

### `ccs.data_quality_log` / `data_quality_rejected_row`

Quality logs contain entity/check/severity/error code/message/rejected count
and details. Rejected rows contain source metadata, check name, reason, and
the original JSON payload.

## Staging tables

All staging tables contain `source_system`, `source_record_id`,
`source_updated_at`, `etl_run_id`, `ingested_at`, and `source_payload`.

| Table | Business fields |
|---|---|
| `stg_customers` | customer ID, name, email, phone, address, city, region, postal code, country |
| `stg_products` | product ID, SKU, name, category, unit price |
| `stg_warehouses` | warehouse ID, name, address, city, region, postal code, country |
| `stg_sales` | order ID, line ID, customer/product/warehouse IDs, order timestamp, quantity, prices, discount, currency |
| `stg_deliveries` | delivery ID, order/line IDs, attempt, carrier, status, ship/delivery timestamps, fee, currency |

## Dimensions

### `dim_customer`

Key `customer_key`; source system and source customer ID; first/last name,
email, phone, street address, city, region, postal code, country;
`effective_from`, `effective_to`, `is_current`.

### `dim_product`

Key `product_key`; source system and source product ID; SKU, product name,
category; effective range and current flag.

### `dim_warehouse`

Key `warehouse_key`; source system and source warehouse ID; name and address
fields; effective range and current flag.

### `dim_time`

`time_key` is `YYYYMMDD`, with full date, year, quarter, month, day, name,
weekend flag, and unknown flag. Key `0` is the unknown row.

## Facts

### `fact_sales`

Partition key `sale_date`; `sale_key`; `time_key`; order and line IDs;
customer/product/warehouse keys; quantity; unit price; discount; gross/net
amount; currency; loaded timestamp.

### `fact_deliveries`

Partition key `delivery_date`; `delivery_key`; `time_key`; delivery ID,
attempt, order/line IDs; customer/product/warehouse keys; carrier/status;
ship/delivery timestamps; fee; currency; loaded timestamp.

## Views

| View | Purpose |
|---|---|
| `vw_sales_daily` | Daily product/warehouse sales aggregates |
| `vw_delivery_summary` | Daily warehouse/status delivery aggregates |
| `vw_customers_masked` | Current customers with masked email/phone |
| `staging.vw_etl_*_v1` | Source-compatible extract projections |