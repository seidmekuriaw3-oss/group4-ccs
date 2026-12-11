BEGIN;

CREATE VIEW staging.vw_etl_customers_v1 AS
SELECT source_system, source_record_id, ingested_at, etl_run_id,
       customer_id, first_name, last_name, email, phone, street_address,
       city, region, postal_code, country, source_payload
FROM staging.stg_customers;

CREATE VIEW staging.vw_etl_products_v1 AS
SELECT source_system, source_record_id, ingested_at, etl_run_id,
       product_id, sku, product_name, category, unit_price, source_payload
FROM staging.stg_products;

CREATE VIEW staging.vw_etl_warehouses_v1 AS
SELECT source_system, source_record_id, ingested_at, etl_run_id,
       warehouse_id, warehouse_name, street_address, city, region,
       postal_code, country, source_payload
FROM staging.stg_warehouses;

CREATE VIEW staging.vw_etl_sales_v1 AS
SELECT source_system, source_record_id, ingested_at, etl_run_id,
       order_id, order_line_id, customer_id, product_id, warehouse_id,
       order_ts, quantity, unit_price, discount_amount, currency_code,
       source_payload
FROM staging.stg_sales;

CREATE VIEW staging.vw_etl_deliveries_v1 AS
SELECT source_system, source_record_id, ingested_at, etl_run_id,
       delivery_id, order_id, order_line_id, attempt_no, carrier,
       delivery_status, shipped_at, delivered_at, delivery_fee,
       currency_code, source_payload
FROM staging.stg_deliveries;

CREATE VIEW warehouse.vw_sales_daily
WITH (security_barrier = true) AS
SELECT
    t.full_date AS sale_date,
    p.product_key,
    p.product_name,
    w.warehouse_key,
    w.warehouse_name,
    f.currency_code,
    count(*) AS order_line_count,
    sum(f.quantity) AS units_sold,
    sum(f.gross_amount) AS gross_sales,
    sum(f.discount_amount) AS discounts,
    sum(f.net_amount) AS net_sales
FROM warehouse.fact_sales AS f
JOIN warehouse.dim_time AS t ON t.time_key = f.time_key
JOIN warehouse.dim_product AS p ON p.product_key = f.product_key
JOIN warehouse.dim_warehouse AS w ON w.warehouse_key = f.warehouse_key
GROUP BY t.full_date, p.product_key, p.product_name,
         w.warehouse_key, w.warehouse_name, f.currency_code;

CREATE VIEW warehouse.vw_delivery_summary
WITH (security_barrier = true) AS
SELECT
    t.full_date AS delivery_date,
    w.warehouse_key,
    w.warehouse_name,
    f.delivery_status,
    f.currency_code,
    count(*) AS delivery_attempts,
    count(*) FILTER (WHERE f.delivered_at IS NOT NULL) AS delivered_attempts,
    sum(f.delivery_fee) AS total_delivery_fees
FROM warehouse.fact_deliveries AS f
JOIN warehouse.dim_time AS t ON t.time_key = f.time_key
JOIN warehouse.dim_warehouse AS w ON w.warehouse_key = f.warehouse_key
GROUP BY t.full_date, w.warehouse_key, w.warehouse_name,
         f.delivery_status, f.currency_code;

CREATE VIEW warehouse.vw_customers_masked
WITH (security_barrier = true) AS
SELECT
    customer_key,
    'Customer-' || customer_key::text AS customer_label,
    CASE
        WHEN email IS NULL THEN NULL
        WHEN email ~ '^[^@]+@[^@]+$'
            THEN left(email, 1) || '***@' || split_part(email, '@', 2)
        ELSE '***'
    END AS email_masked,
    CASE
        WHEN phone IS NULL THEN NULL
        WHEN length(phone) >= 4 THEN '***' || right(phone, 4)
        ELSE '***'
    END AS phone_masked,
    city,
    region,
    country
FROM warehouse.dim_customer
WHERE is_current;

COMMIT;