BEGIN;

CREATE OR REPLACE VIEW warehouse.vw_customers_masked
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
        WHEN length(regexp_replace(phone, '[^0-9]', '', 'g')) >= 4
            THEN '***' || right(regexp_replace(phone, '[^0-9]', '', 'g'), 4)
        ELSE '***'
    END AS phone_masked,
    city,
    region,
    country
FROM warehouse.dim_customer
WHERE is_current
  AND customer_key <> 0;

COMMENT ON VIEW warehouse.vw_customers_masked IS
    'Current customers with masked contact fields; omits source identifiers, names, and street addresses.';

GRANT SELECT ON warehouse.vw_customers_masked TO analyst, ops_manager;

COMMIT;