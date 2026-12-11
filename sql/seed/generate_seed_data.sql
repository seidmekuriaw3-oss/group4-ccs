BEGIN;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL max_parallel_workers_per_gather = 0;
SELECT setseed(0.4242);

INSERT INTO ccs.etl_run_log (
    run_id, pipeline_name, source_system, status, started_at, finished_at, trace_id
)
VALUES (
    '00000000-0000-4000-8000-000000000001',
    'seed_data',
    'oms',
    'running',
    transaction_timestamp(),
    NULL,
    'deterministic-seed-v1'
)
ON CONFLICT (run_id) DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM ccs.etl_run_log
        WHERE run_id = '00000000-0000-4000-8000-000000000001'
          AND pipeline_name = 'seed_data'
          AND source_system = 'oms'
    ) THEN
        RAISE EXCEPTION 'reserved deterministic seed run_id is already in use';
    END IF;
END
$$;

UPDATE ccs.etl_run_log
SET status = 'running',
    started_at = transaction_timestamp(),
    finished_at = NULL,
    rows_extracted = 0,
    rows_loaded = 0,
    error_code = NULL,
    error_detail = NULL
WHERE run_id = '00000000-0000-4000-8000-000000000001'
  AND pipeline_name = 'seed_data'
  AND source_system = 'oms';

INSERT INTO staging.stg_customers (
    source_system, source_record_id, customer_id, first_name, last_name,
    email, phone, street_address, city, region, postal_code, country,
    source_updated_at, etl_run_id, ingested_at, source_payload
)
SELECT
    'dms',
    'seed-customer-record-' || lpad(g::text, 5, '0'),
    'SEED-CUST-' || lpad(g::text, 5, '0'),
    CASE WHEN g % 2 = 0 THEN 'Jordan' ELSE 'Taylor' END,
    'Customer' || lpad(g::text, 5, '0'),
    'customer' || g::text || '@example.test',
    '+1-416-555-' || lpad((g % 10000)::text, 4, '0'),
    (100 + g % 900)::text || ' Sample Street',
    CASE WHEN g % 10 < 7 THEN 'Toronto' ELSE 'Calgary' END,
    CASE WHEN g % 10 < 7 THEN 'ON' ELSE 'AB' END,
    lpad((10000 + g % 89999)::text, 5, '0'),
    'CA',
    timestamptz '2025-01-01 00:00:00+00' + (g % 365) * interval '1 day',
    '00000000-0000-4000-8000-000000000001',
    timestamptz '2025-01-01 00:00:00+00' + (g % 365) * interval '1 day',
    jsonb_build_object('seed_version', 1, 'source', 'dms')
FROM generate_series(1, 3000) AS series(g)
ON CONFLICT (source_system, customer_id) DO NOTHING;

INSERT INTO staging.stg_products (
    source_system, source_record_id, product_id, sku, product_name,
    category, unit_price, source_updated_at, etl_run_id, ingested_at,
    source_payload
)
SELECT
    'dms',
    'seed-product-record-' || lpad(g::text, 4, '0'),
    'SEED-PROD-' || lpad(g::text, 4, '0'),
    'SKU-SEED-' || lpad(g::text, 4, '0'),
    CASE WHEN g <= 5 THEN 'Hot Item ' ELSE 'Product ' END || g::text,
    CASE WHEN g % 4 = 0 THEN 'Home'
         WHEN g % 4 = 1 THEN 'Electronics'
         WHEN g % 4 = 2 THEN 'Apparel'
         ELSE 'Kitchen' END,
    round((5 + random() * 195)::numeric, 2),
    timestamptz '2025-01-01 00:00:00+00',
    '00000000-0000-4000-8000-000000000001',
    timestamptz '2025-01-01 00:00:00+00',
    jsonb_build_object('seed_version', 1, 'source', 'dms')
FROM generate_series(1, 200) AS series(g)
ON CONFLICT (source_system, product_id) DO NOTHING;

INSERT INTO staging.stg_warehouses (
    source_system, source_record_id, warehouse_id, warehouse_name,
    street_address, city, region, postal_code, country, source_updated_at,
    etl_run_id, ingested_at, source_payload
)
SELECT
    'wms',
    'seed-warehouse-record-' || lpad(g::text, 3, '0'),
    'SEED-WH-' || lpad(g::text, 3, '0'),
    CASE WHEN g <= 8 THEN 'High Volume ' ELSE 'Regional ' END || 'Warehouse ' || g::text,
    (500 + g)::text || ' Logistics Way',
    CASE WHEN g <= 8 THEN 'Toronto'
         WHEN g <= 15 THEN 'Vancouver'
         ELSE 'Montreal' END,
    CASE WHEN g <= 8 THEN 'ON'
         WHEN g <= 15 THEN 'BC'
         ELSE 'QC' END,
    lpad((20000 + g)::text, 5, '0'),
    'CA',
    timestamptz '2025-01-01 00:00:00+00',
    '00000000-0000-4000-8000-000000000001',
    timestamptz '2025-01-01 00:00:00+00',
    jsonb_build_object('seed_version', 1, 'source', 'wms')
FROM generate_series(1, 25) AS series(g)
ON CONFLICT (source_system, warehouse_id) DO NOTHING;

INSERT INTO warehouse.dim_customer (
    source_system, source_customer_id, first_name, last_name, email, phone,
    street_address, city, region, postal_code, country,
    effective_from, effective_to, is_current
)
SELECT
    'dms',
    c.customer_id,
    CASE WHEN c.first_name = 'Jordan' THEN 'Jamie' ELSE 'Morgan' END,
    'Former ' || c.last_name,
    replace(c.email, '@', '+legacy@'),
    c.phone,
    c.street_address,
    c.city,
    c.region,
    c.postal_code,
    c.country,
    timestamptz '2024-01-01 00:00:00+00',
    timestamptz '2025-01-01 00:00:00+00',
    false
FROM staging.stg_customers AS c
WHERE c.source_system = 'dms'
  AND c.source_record_id LIKE 'seed-customer-record-%'
  AND NOT EXISTS (
      SELECT 1
      FROM warehouse.dim_customer AS d
      WHERE d.source_system = 'dms'
        AND d.source_customer_id = c.customer_id
        AND d.effective_from = timestamptz '2024-01-01 00:00:00+00'
  );

INSERT INTO warehouse.dim_customer (
    source_system, source_customer_id, first_name, last_name, email, phone,
    street_address, city, region, postal_code, country,
    effective_from, effective_to, is_current
)
SELECT
    'dms',
    c.customer_id,
    c.first_name,
    c.last_name,
    c.email,
    c.phone,
    c.street_address,
    c.city,
    c.region,
    c.postal_code,
    c.country,
    timestamptz '2025-01-01 00:00:00+00',
    'infinity'::timestamptz,
    true
FROM staging.stg_customers AS c
WHERE c.source_system = 'dms'
  AND c.source_record_id LIKE 'seed-customer-record-%'
  AND NOT EXISTS (
      SELECT 1
      FROM warehouse.dim_customer AS d
      WHERE d.source_system = 'dms'
        AND d.source_customer_id = c.customer_id
        AND d.effective_from = timestamptz '2025-01-01 00:00:00+00'
  );

INSERT INTO warehouse.dim_product (
    source_system, source_product_id, sku, product_name, category,
    effective_from, effective_to, is_current
)
SELECT
    'dms',
    p.product_id,
    p.sku,
    'Legacy ' || p.product_name,
    p.category,
    timestamptz '2024-01-01 00:00:00+00',
    timestamptz '2025-01-01 00:00:00+00',
    false
FROM staging.stg_products AS p
WHERE p.source_system = 'dms'
  AND p.source_record_id LIKE 'seed-product-record-%'
  AND NOT EXISTS (
      SELECT 1
      FROM warehouse.dim_product AS d
      WHERE d.source_system = 'dms'
        AND d.source_product_id = p.product_id
        AND d.effective_from = timestamptz '2024-01-01 00:00:00+00'
  );

INSERT INTO warehouse.dim_product (
    source_system, source_product_id, sku, product_name, category,
    effective_from, effective_to, is_current
)
SELECT
    'dms',
    p.product_id,
    p.sku,
    p.product_name,
    p.category,
    timestamptz '2025-01-01 00:00:00+00',
    'infinity'::timestamptz,
    true
FROM staging.stg_products AS p
WHERE p.source_system = 'dms'
  AND p.source_record_id LIKE 'seed-product-record-%'
  AND NOT EXISTS (
      SELECT 1
      FROM warehouse.dim_product AS d
      WHERE d.source_system = 'dms'
        AND d.source_product_id = p.product_id
        AND d.effective_from = timestamptz '2025-01-01 00:00:00+00'
  );

INSERT INTO warehouse.dim_warehouse (
    source_system, source_warehouse_id, warehouse_name, street_address,
    city, region, postal_code, country, effective_from, effective_to, is_current
)
SELECT
    'wms',
    w.warehouse_id,
    'Legacy ' || w.warehouse_name,
    w.street_address,
    w.city,
    w.region,
    w.postal_code,
    w.country,
    timestamptz '2024-01-01 00:00:00+00',
    timestamptz '2025-01-01 00:00:00+00',
    false
FROM staging.stg_warehouses AS w
WHERE w.source_system = 'wms'
  AND w.source_record_id LIKE 'seed-warehouse-record-%'
  AND NOT EXISTS (
      SELECT 1
      FROM warehouse.dim_warehouse AS d
      WHERE d.source_system = 'wms'
        AND d.source_warehouse_id = w.warehouse_id
        AND d.effective_from = timestamptz '2024-01-01 00:00:00+00'
  );

INSERT INTO warehouse.dim_warehouse (
    source_system, source_warehouse_id, warehouse_name, street_address,
    city, region, postal_code, country, effective_from, effective_to, is_current
)
SELECT
    'wms',
    w.warehouse_id,
    w.warehouse_name,
    w.street_address,
    w.city,
    w.region,
    w.postal_code,
    w.country,
    timestamptz '2025-01-01 00:00:00+00',
    'infinity'::timestamptz,
    true
FROM staging.stg_warehouses AS w
WHERE w.source_system = 'wms'
  AND w.source_record_id LIKE 'seed-warehouse-record-%'
  AND NOT EXISTS (
      SELECT 1
      FROM warehouse.dim_warehouse AS d
      WHERE d.source_system = 'wms'
        AND d.source_warehouse_id = w.warehouse_id
        AND d.effective_from = timestamptz '2025-01-01 00:00:00+00'
  );

INSERT INTO staging.stg_sales (
    source_system, source_record_id, order_id, order_line_id,
    customer_id, product_id, warehouse_id, order_ts, quantity,
    unit_price, discount_amount, currency_code, source_updated_at,
    etl_run_id, ingested_at, source_payload
)
SELECT
    'oms',
    'seed-sales-record-' || lpad(g::text, 7, '0'),
    'SEED-ORDER-' || lpad(((g - 1) / 2 + 1)::text, 7, '0'),
    (((g - 1) % 2) + 1)::text,
    'SEED-CUST-' || lpad(
        (CASE WHEN g % 5 = 0 THEN 1 + g % 50 ELSE 51 + g % 2950 END)::text,
        5, '0'
    ),
    'SEED-PROD-' || lpad(
        (CASE WHEN g % 10 < 7 THEN 1 + g % 5 ELSE 6 + g % 195 END)::text,
        4, '0'
    ),
    'SEED-WH-' || lpad(
        (CASE WHEN g % 4 <> 0 THEN 1 + g % 8 ELSE 9 + g % 17 END)::text,
        3, '0'
    ),
    timestamptz '2025-01-01 00:00:00+00'
        + (g % 365) * interval '1 day'
        + (g * 7919 % 86400) * interval '1 second',
    1 + g % 5,
    p.unit_price,
    CASE WHEN g % 5 = 0 THEN round(p.unit_price * 0.05, 2) ELSE 0::numeric END,
    'CAD',
    timestamptz '2025-01-01 00:00:00+00'
        + (g % 365) * interval '1 day',
    '00000000-0000-4000-8000-000000000001',
    timestamptz '2025-01-01 00:00:00+00'
        + (g % 365) * interval '1 day',
    jsonb_build_object('seed_version', 1, 'source', 'oms')
FROM generate_series(1, 120000) AS series(g)
JOIN staging.stg_products AS p
  ON p.source_system = 'dms'
 AND p.product_id = 'SEED-PROD-' || lpad(
        (CASE WHEN g % 10 < 7 THEN 1 + g % 5 ELSE 6 + g % 195 END)::text,
        4, '0'
    )
ON CONFLICT (source_system, order_id, order_line_id) DO NOTHING;

INSERT INTO staging.stg_deliveries (
    source_system, source_record_id, delivery_id, order_id, order_line_id,
    attempt_no, carrier, delivery_status, shipped_at, delivered_at,
    delivery_fee, currency_code, source_updated_at, etl_run_id, ingested_at,
    source_payload
)
SELECT
    'wms',
    'seed-delivery-record-' || lpad(g::text, 7, '0'),
    'SEED-DELIVERY-' || lpad(g::text, 7, '0'),
    'SEED-ORDER-' || lpad(((g - 1) / 2 + 1)::text, 7, '0'),
    (((g - 1) % 2) + 1)::text,
    1,
    CASE WHEN g % 3 = 0 THEN 'NorthStar' ELSE 'MapleShip' END,
    CASE WHEN g % 12 = 0 THEN 'in_transit' ELSE 'delivered' END,
    s.order_ts + interval '4 hours',
    CASE WHEN g % 12 = 0 THEN NULL ELSE s.order_ts + interval '28 hours' END,
    round((4 + (g % 1600)::numeric / 100), 2),
    'CAD',
    s.order_ts + interval '28 hours',
    '00000000-0000-4000-8000-000000000001',
    s.order_ts + interval '28 hours',
    jsonb_build_object('seed_version', 1, 'source', 'wms')
FROM generate_series(1, 120000) AS series(g)
JOIN staging.stg_sales AS s
  ON s.source_system = 'oms'
 AND s.order_id = 'SEED-ORDER-' || lpad(((g - 1) / 2 + 1)::text, 7, '0')
 AND s.order_line_id = (((g - 1) % 2) + 1)::text
WHERE g % 4 = 0
ON CONFLICT (source_system, delivery_id, attempt_no) DO NOTHING;

INSERT INTO warehouse.fact_sales (
    sale_date, time_key, order_id, order_line_id, customer_key,
    product_key, warehouse_key, quantity, unit_price, discount_amount,
    gross_amount, net_amount, currency_code
)
SELECT
    s.order_ts::date,
    to_char(s.order_ts AT TIME ZONE 'UTC', 'YYYYMMDD')::integer,
    s.order_id,
    s.order_line_id,
    coalesce(customer.customer_key, 0),
    coalesce(product.product_key, 0),
    coalesce(warehouse_dim.warehouse_key, 0),
    s.quantity,
    s.unit_price,
    s.discount_amount,
    s.quantity * s.unit_price,
    s.quantity * s.unit_price - s.discount_amount,
    s.currency_code
FROM staging.stg_sales AS s
LEFT JOIN warehouse.dim_customer AS customer
  ON customer.source_system = 'dms'
 AND customer.source_customer_id = s.customer_id
 AND s.order_ts >= customer.effective_from
 AND s.order_ts < customer.effective_to
LEFT JOIN warehouse.dim_product AS product
  ON product.source_system = 'dms'
 AND product.source_product_id = s.product_id
 AND s.order_ts >= product.effective_from
 AND s.order_ts < product.effective_to
LEFT JOIN warehouse.dim_warehouse AS warehouse_dim
  ON warehouse_dim.source_system = 'wms'
 AND warehouse_dim.source_warehouse_id = s.warehouse_id
 AND s.order_ts >= warehouse_dim.effective_from
 AND s.order_ts < warehouse_dim.effective_to
WHERE s.source_system = 'oms'
  AND s.source_record_id LIKE 'seed-sales-record-%'
ON CONFLICT (sale_date, order_id, order_line_id) DO NOTHING;

INSERT INTO warehouse.fact_deliveries (
    delivery_date, time_key, delivery_id, attempt_no, order_id, order_line_id,
    customer_key, product_key, warehouse_key, carrier, delivery_status,
    shipped_at, delivered_at, delivery_fee, currency_code
)
SELECT
    d.delivery_date,
    to_char(d.delivery_date, 'YYYYMMDD')::integer,
    d.delivery_id,
    d.attempt_no,
    d.order_id,
    d.order_line_id,
    sales.customer_key,
    sales.product_key,
    sales.warehouse_key,
    d.carrier,
    d.delivery_status,
    d.shipped_at,
    d.delivered_at,
    d.delivery_fee,
    d.currency_code
FROM (
    SELECT delivery.*,
           coalesce(delivery.delivered_at, delivery.shipped_at, sale.order_ts)::date AS delivery_date
    FROM staging.stg_deliveries AS delivery
    JOIN staging.stg_sales AS sale
      ON sale.source_system = 'oms'
     AND sale.order_id = delivery.order_id
     AND sale.order_line_id = delivery.order_line_id
    WHERE delivery.source_system = 'wms'
      AND delivery.source_record_id LIKE 'seed-delivery-record-%'
) AS d
JOIN warehouse.fact_sales AS sales
  ON sales.order_id = d.order_id
 AND sales.order_line_id = d.order_line_id
ON CONFLICT (delivery_date, delivery_id, attempt_no) DO NOTHING;

UPDATE ccs.etl_run_log AS run
SET rows_extracted = (
        SELECT count(*)
        FROM (
            SELECT source_record_id FROM staging.stg_customers WHERE etl_run_id = run.run_id
            UNION ALL
            SELECT source_record_id FROM staging.stg_products WHERE etl_run_id = run.run_id
            UNION ALL
            SELECT source_record_id FROM staging.stg_warehouses WHERE etl_run_id = run.run_id
            UNION ALL
            SELECT source_record_id FROM staging.stg_sales WHERE etl_run_id = run.run_id
            UNION ALL
            SELECT source_record_id FROM staging.stg_deliveries WHERE etl_run_id = run.run_id
        ) AS staged
    ),
    rows_loaded = (
        (SELECT count(*) FROM warehouse.fact_sales WHERE order_id LIKE 'SEED-ORDER-%')
        + (SELECT count(*) FROM warehouse.fact_deliveries WHERE delivery_id LIKE 'SEED-DELIVERY-%')
    ),
    status = 'succeeded',
    finished_at = transaction_timestamp(),
    error_code = NULL,
    error_detail = NULL
WHERE run.run_id = '00000000-0000-4000-8000-000000000001';

COMMIT;