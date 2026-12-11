BEGIN;

DO $$
DECLARE
    role_name text;
    relation record;
    relation_type text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY[
        'dba_admin',
        'etl_service',
        'analyst',
        'exec_dashboard',
        'ops_manager'
    ] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', role_name);
        END IF;
        EXECUTE format(
            'ALTER ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT',
            role_name
        );
    END LOOP;

    EXECUTE format('GRANT CREATE ON DATABASE %I TO dba_admin', current_database());
    ALTER SCHEMA ccs OWNER TO dba_admin;
    ALTER SCHEMA staging OWNER TO dba_admin;
    ALTER SCHEMA warehouse OWNER TO dba_admin;
    EXECUTE format('REVOKE CREATE ON DATABASE %I FROM dba_admin', current_database());

    FOR relation IN
        SELECT namespace.nspname, class.relname, class.relkind
        FROM pg_class AS class
        JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
        WHERE namespace.nspname IN ('ccs', 'staging', 'warehouse')
          AND class.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
          AND (
              class.relkind <> 'S'
              OR NOT EXISTS (
                  SELECT 1
                  FROM pg_depend AS ownership
                  WHERE ownership.classid = 'pg_class'::regclass
                    AND ownership.objid = class.oid
                    AND ownership.refclassid = 'pg_class'::regclass
                    AND ownership.deptype IN ('a', 'i')
              )
          )
          AND NOT EXISTS (
              SELECT 1
              FROM pg_depend AS dependency
              WHERE dependency.classid = 'pg_class'::regclass
                AND dependency.objid = class.oid
                AND dependency.deptype = 'e'
          )
    LOOP
        relation_type := CASE relation.relkind
            WHEN 'v' THEN 'VIEW'
            WHEN 'm' THEN 'MATERIALIZED VIEW'
            WHEN 'S' THEN 'SEQUENCE'
            WHEN 'f' THEN 'FOREIGN TABLE'
            ELSE 'TABLE'
        END;
        EXECUTE format(
            'ALTER %s %I.%I OWNER TO dba_admin',
            relation_type,
            relation.nspname,
            relation.relname
        );
    END LOOP;
END
$$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA ccs, staging, warehouse FROM PUBLIC;
GRANT ALL ON SCHEMA ccs, staging, warehouse TO dba_admin;
GRANT USAGE ON SCHEMA ccs, staging, warehouse TO etl_service;
GRANT USAGE ON SCHEMA warehouse TO analyst, exec_dashboard, ops_manager;

DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO dba_admin, etl_service, analyst, exec_dashboard, ops_manager',
        current_database()
    );
END
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA ccs, staging, warehouse FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA ccs, staging, warehouse FROM PUBLIC;

GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA ccs, staging, warehouse TO dba_admin;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA ccs, staging, warehouse TO dba_admin;

GRANT SELECT, INSERT, UPDATE ON staging.stg_customers,
    staging.stg_products,
    staging.stg_warehouses,
    staging.stg_sales,
    staging.stg_deliveries TO etl_service;
GRANT SELECT ON staging.vw_etl_customers_v1,
    staging.vw_etl_products_v1,
    staging.vw_etl_warehouses_v1,
    staging.vw_etl_sales_v1,
    staging.vw_etl_deliveries_v1 TO etl_service;
GRANT SELECT, INSERT, UPDATE ON ccs.etl_run_log, ccs.etl_watermark TO etl_service;
GRANT SELECT, INSERT ON ccs.data_quality_log TO etl_service;
GRANT SELECT, INSERT, UPDATE ON warehouse.dim_customer,
    warehouse.dim_product,
    warehouse.dim_warehouse,
    warehouse.fact_sales,
    warehouse.fact_deliveries TO etl_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA ccs, warehouse TO etl_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA staging TO etl_service;

GRANT SELECT ON warehouse.vw_sales_daily,
    warehouse.vw_delivery_summary,
    warehouse.vw_customers_masked TO analyst;
GRANT SELECT ON warehouse.vw_sales_daily,
    warehouse.vw_delivery_summary TO exec_dashboard;
GRANT SELECT ON warehouse.vw_delivery_summary,
    warehouse.vw_customers_masked TO ops_manager;

COMMIT;