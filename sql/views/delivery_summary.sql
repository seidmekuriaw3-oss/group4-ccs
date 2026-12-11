BEGIN;

CREATE OR REPLACE VIEW warehouse.vw_delivery_summary
WITH (security_barrier = true) AS
SELECT
    f.delivery_date,
    w.warehouse_key,
    w.warehouse_name,
    f.delivery_status,
    f.currency_code,
    count(*) AS delivery_attempts,
    count(*) FILTER (WHERE f.delivered_at IS NOT NULL) AS delivered_attempts,
    sum(f.delivery_fee) AS total_delivery_fees,
    round(avg(ccs.fulfillment_minutes(f.shipped_at, f.delivered_at))
        FILTER (WHERE f.shipped_at IS NOT NULL AND f.delivered_at IS NOT NULL), 2)
        AS avg_fulfillment_minutes
FROM warehouse.fact_deliveries AS f
JOIN warehouse.dim_warehouse AS w
  ON w.warehouse_key = f.warehouse_key
GROUP BY f.delivery_date, w.warehouse_key, w.warehouse_name,
         f.delivery_status, f.currency_code;

COMMENT ON VIEW warehouse.vw_delivery_summary IS
    'Daily delivery aggregates by warehouse, status, and currency; contains no customer PII.';

GRANT SELECT ON warehouse.vw_delivery_summary TO analyst, exec_dashboard, ops_manager;

COMMIT;