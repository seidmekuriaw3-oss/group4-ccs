\set ON_ERROR_STOP on

BEGIN;

INSERT INTO warehouse.dim_customer (
    source_system,
    source_customer_id,
    first_name,
    last_name,
    email,
    phone,
    street_address,
    city,
    region,
    postal_code,
    country,
    effective_from,
    effective_to,
    is_current
)
VALUES (
    'rbac-test',
    '__RBAC_TEST__',
    'Private',
    'Customer',
    'private.customer@example.test',
    '+1-416-555-1234',
    '123 Hidden Street',
    'Toronto',
    'ON',
    'M5V',
    'CA',
    '-infinity'::timestamptz,
    'infinity'::timestamptz,
    true
);

CREATE TEMP TABLE rbac_customer_key AS
SELECT customer_key
FROM warehouse.dim_customer
WHERE source_system = 'rbac-test'
  AND source_customer_id = '__RBAC_TEST__';

DO $$
DECLARE
    masked_email text;
    masked_phone text;
    ignored_count bigint;
    test_customer_key bigint;
BEGIN
    SELECT customer_key
    INTO test_customer_key
    FROM rbac_customer_key;

    EXECUTE 'SET ROLE analyst';
    EXECUTE
        'SELECT email_masked, phone_masked '
        'FROM warehouse.vw_customers_masked '
        'WHERE customer_key=$1'
        INTO masked_email, masked_phone
        USING test_customer_key;

    IF masked_email IS NULL OR masked_email LIKE '%private.customer%' THEN
        RAISE EXCEPTION 'analyst received unmasked email';
    END IF;
    IF masked_phone IS NULL OR masked_phone <> '***1234' THEN
        RAISE EXCEPTION 'analyst received invalid phone masking';
    END IF;

    BEGIN
        EXECUTE 'SELECT email FROM warehouse.dim_customer LIMIT 1';
        RAISE EXCEPTION 'analyst can read raw customer PII';
    EXCEPTION
        WHEN insufficient_privilege THEN
            NULL;
    END;
    EXECUTE 'RESET ROLE';

    EXECUTE 'SET ROLE exec_dashboard';
    BEGIN
        EXECUTE 'SELECT customer_key FROM warehouse.vw_customers_masked LIMIT 1';
        RAISE EXCEPTION 'exec_dashboard can read masked customer view';
    EXCEPTION
        WHEN insufficient_privilege THEN
            NULL;
    END;
    EXECUTE 'RESET ROLE';

    EXECUTE 'SET ROLE ops_manager';
    EXECUTE 'SELECT count(*) FROM warehouse.vw_customers_masked'
        INTO ignored_count;
    BEGIN
        EXECUTE 'SELECT count(*) FROM warehouse.vw_sales_daily';
        RAISE EXCEPTION 'ops_manager can read sales summary';
    EXCEPTION
        WHEN insufficient_privilege THEN
            NULL;
    END;
    EXECUTE 'RESET ROLE';

    EXECUTE 'SET ROLE etl_service';
    EXECUTE 'SELECT count(*) FROM staging.stg_customers'
        INTO ignored_count;
    BEGIN
        EXECUTE 'SELECT customer_key FROM warehouse.vw_customers_masked LIMIT 1';
        RAISE EXCEPTION 'etl_service can read masked customer view';
    EXCEPTION
        WHEN insufficient_privilege THEN
            NULL;
    END;
    EXECUTE 'RESET ROLE';
END
$$;

DO $$
DECLARE
    raw_column_count integer;
BEGIN
    SELECT count(*)
    INTO raw_column_count
    FROM information_schema.columns
    WHERE table_schema = 'warehouse'
      AND table_name = 'vw_customers_masked'
      AND column_name IN (
          'email', 'phone', 'first_name', 'last_name', 'street_address'
      );
    IF raw_column_count <> 0 THEN
        RAISE EXCEPTION 'masked customer view exposes raw PII columns';
    END IF;
END
$$;

ROLLBACK;