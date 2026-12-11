# Database design and ERD

## Goals

The database separates source ingestion, control metadata, and analytical
storage. It is designed for deterministic reprocessing, source-system
traceability, SCD2 history, partition pruning, and least-privilege reporting.

## Schemas

| Schema | Responsibility |
|---|---|
| `ccs` | ETL run control, watermarks, quality logs, audit records |
| `staging` | Append/upsert landing tables and extract views |
| `warehouse` | SCD2 dimensions, partitioned facts, analytics and masked views |

## Entity relationship diagram

```mermaid
erDiagram
    ETL_RUN_LOG ||--o{ ETL_WATERMARK : "last_successful_run"
    ETL_RUN_LOG ||--o{ DATA_QUALITY_LOG : "run_id"
    ETL_RUN_LOG ||--o{ DATA_QUALITY_REJECTED_ROW : "run_id"
    ETL_RUN_LOG ||--o{ STG_CUSTOMERS : "etl_run_id"
    ETL_RUN_LOG ||--o{ STG_PRODUCTS : "etl_run_id"
    ETL_RUN_LOG ||--o{ STG_WAREHOUSES : "etl_run_id"
    ETL_RUN_LOG ||--o{ STG_SALES : "etl_run_id"
    ETL_RUN_LOG ||--o{ STG_DELIVERIES : "etl_run_id"

    STG_SALES }o--|| DIM_CUSTOMER : "customer natural key"
    STG_SALES }o--|| DIM_PRODUCT : "product natural key"
    STG_SALES }o--|| DIM_WAREHOUSE : "warehouse natural key"
    STG_DELIVERIES }o--|| STG_SALES : "order line"

    DIM_TIME ||--o{ FACT_SALES : "time_key"
    DIM_CUSTOMER ||--o{ FACT_SALES : "customer_key"
    DIM_PRODUCT ||--o{ FACT_SALES : "product_key"
    DIM_WAREHOUSE ||--o{ FACT_SALES : "warehouse_key"
    DIM_TIME ||--o{ FACT_DELIVERIES : "time_key"
    DIM_CUSTOMER ||--o{ FACT_DELIVERIES : "customer_key"
    DIM_PRODUCT ||--o{ FACT_DELIVERIES : "product_key"
    DIM_WAREHOUSE ||--o{ FACT_DELIVERIES : "warehouse_key"

    FACT_SALES ||--o{ FACT_DELIVERIES : "order_id + order_line_id"
```

The ERD shows logical relationships. The fact tables store dimension keys;
delivery facts copy the keys from the matching sale fact and do not have
database foreign keys to the sale fact.

## Core constraints

- Staging natural keys are unique by source and business key.
- `source_record_id` is unique within each source.
- `etl_run_id` may reference only a running run through trigger enforcement.
- Fact keys are generated and facts are unique by sale/delivery date and
  business key.
- Fact amounts are checked for arithmetic consistency.
- `dim_time` has key `0` for unknown time and dates from 1900 through 2100.
- Fact date partitions exist for 2018-2035 plus a default partition.
- SCD2 dimensions prohibit overlapping effective ranges and allow one current
  row per source natural key.

## Migration order

1. `001`: schemas and extensions
2. `002`: ETL metadata and staging
3. `003`: SCD2 dimensions and time
4. `004`: partitioned facts
5. `005`: analytics and masked views
6. `006`: roles and grants
7. `007`: audit table, DDL event trigger, pgaudit validation

Procedures are applied separately because they are not Docker-entrypoint
migrations. `data_quality_checks.sql`, `etl_run_batch.sql`, and
`analytics_functions.sql` must be applied after migrations.