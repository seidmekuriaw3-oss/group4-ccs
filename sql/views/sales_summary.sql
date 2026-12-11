BEGIN;

CREATE OR REPLACE VIEW warehouse.vw_sales_daily
WITH (security_barrier = true) AS
SELECT
    f.sale_date,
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
JOIN warehouse.dim_product AS p
  ON p.product_key = f.product_key
JOIN warehouse.dim_warehouse AS w
  ON w.warehouse_key = f.warehouse_key
GROUP BY f.sale_date, p.product_key, p.product_name,
         w.warehouse_key, w.warehouse_name, f.currency_code;

COMMENT ON VIEW warehouse.vw_sales_daily IS
    'Daily sales aggregates by product, warehouse, and currency; contains no customer PII.';

GRANT SELECT ON warehouse.vw_sales_daily TO analyst, exec_dashboard;

COMMIT;