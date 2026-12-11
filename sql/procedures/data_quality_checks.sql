BEGIN;

CREATE TABLE IF NOT EXISTS ccs.data_quality_rejected_row (
    rejected_row_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES ccs.etl_run_log (run_id) ON DELETE CASCADE,
    entity_name text NOT NULL,
    source_system text NOT NULL CHECK (source_system IN ('dms', 'oms', 'wms')),
    source_record_id text NOT NULL,
    check_name text NOT NULL,
    reason text NOT NULL,
    row_payload jsonb NOT NULL,
    first_rejected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (run_id, entity_name, source_system, source_record_id, check_name)
);

CREATE INDEX IF NOT EXISTS data_quality_rejected_run_idx
    ON ccs.data_quality_rejected_row (run_id, first_rejected_at DESC);

CREATE OR REPLACE FUNCTION ccs.enforce_staging_run_is_active()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
DECLARE
    v_run_status text;
BEGIN
    IF NEW.etl_run_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT status
    INTO v_run_status
    FROM ccs.etl_run_log
    WHERE run_id = NEW.etl_run_id
    FOR SHARE;

    IF NOT FOUND OR v_run_status <> 'running' THEN
        RAISE EXCEPTION 'staging rows must reference a running ETL run'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$$;

ALTER FUNCTION ccs.enforce_staging_run_is_active() OWNER TO dba_admin;
REVOKE ALL ON FUNCTION ccs.enforce_staging_run_is_active() FROM PUBLIC;

DO $$
DECLARE
    staging_table text;
BEGIN
    FOREACH staging_table IN ARRAY ARRAY[
        'stg_customers',
        'stg_products',
        'stg_warehouses',
        'stg_sales',
        'stg_deliveries'
    ] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS etl_run_must_be_active ON staging.%I', staging_table);
        EXECUTE format(
            'CREATE TRIGGER etl_run_must_be_active '
            'BEFORE INSERT OR UPDATE ON staging.%I '
            'FOR EACH ROW EXECUTE FUNCTION ccs.enforce_staging_run_is_active()',
            staging_table
        );
    END LOOP;
END
$$;

CREATE OR REPLACE PROCEDURE ccs.log_data_quality_check(
    IN p_run_id uuid,
    IN p_entity_name text,
    IN p_check_name text,
    IN p_violation_count bigint,
    IN p_error_code text,
    IN p_message text,
    IN p_details jsonb DEFAULT '{}'::jsonb
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
BEGIN
    DELETE FROM ccs.data_quality_log
    WHERE run_id = p_run_id
      AND entity_name = p_entity_name
      AND check_name = p_check_name;

    INSERT INTO ccs.data_quality_log (
        run_id, entity_name, check_name, severity, error_code, message,
        rejected_count, details
    )
    VALUES (
        p_run_id, p_entity_name, p_check_name,
        CASE WHEN p_violation_count = 0 THEN 'info' ELSE 'error' END,
        p_error_code, p_message, greatest(p_violation_count, 0),
        coalesce(p_details, '{}'::jsonb)
    );
END
$$;

CREATE OR REPLACE PROCEDURE ccs.record_rejected_row(
    IN p_run_id uuid,
    IN p_entity_name text,
    IN p_source_system text,
    IN p_source_record_id text,
    IN p_check_name text,
    IN p_reason text,
    IN p_row_payload jsonb
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
DECLARE
    v_status text;
BEGIN
    IF nullif(btrim(p_entity_name), '') IS NULL
       OR nullif(btrim(p_source_record_id), '') IS NULL
       OR nullif(btrim(p_check_name), '') IS NULL
       OR nullif(btrim(p_reason), '') IS NULL
       OR p_source_system IS NULL
       OR p_source_system NOT IN ('dms', 'oms', 'wms') THEN
        RAISE EXCEPTION 'invalid rejected-row metadata' USING ERRCODE = '22023';
    END IF;

    SELECT status INTO v_status
    FROM ccs.etl_run_log
    WHERE run_id = p_run_id
    FOR UPDATE;

    IF NOT FOUND OR v_status <> 'running' THEN
        RAISE EXCEPTION 'rejected rows can only be recorded for a running ETL run'
            USING ERRCODE = '55000';
    END IF;

    INSERT INTO ccs.data_quality_rejected_row (
        run_id, entity_name, source_system, source_record_id, check_name, reason, row_payload
    )
    VALUES (
        p_run_id, btrim(p_entity_name), p_source_system, btrim(p_source_record_id),
        btrim(p_check_name), btrim(p_reason), coalesce(p_row_payload, '{}'::jsonb)
    )
    ON CONFLICT (run_id, entity_name, source_system, source_record_id, check_name)
    DO UPDATE SET reason = EXCLUDED.reason,
                  row_payload = EXCLUDED.row_payload,
                  last_seen_at = clock_timestamp();
END
$$;

CREATE OR REPLACE PROCEDURE ccs.run_data_quality_checks(
    IN p_run_id uuid,
    IN p_expected_staged_rows bigint,
    INOUT p_has_errors boolean
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs, staging
AS $$
DECLARE
    v_run_status text;
    v_entity record;
    v_orphan record;
    v_table_rows bigint;
    v_null_rows bigint;
    v_duplicate_rows bigint;
    v_actual_rows bigint := 0;
    v_orphan_rows bigint;
    v_rejected_rows bigint;
BEGIN
    IF p_expected_staged_rows < 0 THEN
        RAISE EXCEPTION 'expected staged row count must not be negative' USING ERRCODE = '22023';
    END IF;

    SELECT status INTO v_run_status
    FROM ccs.etl_run_log
    WHERE run_id = p_run_id
    FOR UPDATE;
    IF NOT FOUND OR v_run_status <> 'running' THEN
        RAISE EXCEPTION 'quality checks require a running ETL run' USING ERRCODE = '55000';
    END IF;
    p_has_errors := false;

    DELETE FROM ccs.data_quality_rejected_row
    WHERE run_id = p_run_id
      AND check_name IN (
          'null_required_fields',
          'duplicate_natural_keys',
          'orphan_customer_keys',
          'orphan_product_keys',
          'orphan_warehouse_keys',
          'orphan_sales_lines'
      );

    FOR v_entity IN
        SELECT *
        FROM (VALUES
            ('customers', 'stg_customers',
             'source_system IS NULL OR source_record_id IS NULL OR customer_id IS NULL',
             'source_system, customer_id'),
            ('products', 'stg_products',
             'source_system IS NULL OR source_record_id IS NULL OR product_id IS NULL OR sku IS NULL OR product_name IS NULL OR unit_price IS NULL',
             'source_system, product_id'),
            ('warehouses', 'stg_warehouses',
             'source_system IS NULL OR source_record_id IS NULL OR warehouse_id IS NULL OR warehouse_name IS NULL',
             'source_system, warehouse_id'),
            ('sales', 'stg_sales',
             'source_system IS NULL OR source_record_id IS NULL OR order_id IS NULL OR order_line_id IS NULL OR customer_id IS NULL OR product_id IS NULL OR warehouse_id IS NULL OR order_ts IS NULL OR quantity IS NULL OR unit_price IS NULL OR currency_code IS NULL',
             'source_system, order_id, order_line_id'),
            ('deliveries', 'stg_deliveries',
             'source_system IS NULL OR source_record_id IS NULL OR delivery_id IS NULL OR order_id IS NULL OR order_line_id IS NULL OR attempt_no IS NULL OR delivery_status IS NULL OR delivery_fee IS NULL OR currency_code IS NULL',
             'source_system, delivery_id, attempt_no')
        ) AS entities(entity_name, table_name, null_predicate, natural_key)
    LOOP
        EXECUTE format(
            'SELECT count(*), count(*) FILTER (WHERE %s), '
            'count(*) - count(DISTINCT (%s)) '
            'FROM staging.%I WHERE etl_run_id = $1',
            v_entity.null_predicate,
            v_entity.natural_key,
            v_entity.table_name
        )
        INTO v_table_rows, v_null_rows, v_duplicate_rows
        USING p_run_id;
        v_actual_rows := v_actual_rows + v_table_rows;

        CALL ccs.log_data_quality_check(
            p_run_id, v_entity.entity_name, 'null_required_fields',
            v_null_rows, 'DQ-NULL-001',
            'Rows with null required staging fields',
            jsonb_build_object('violating_rows', v_null_rows)
        );
        CALL ccs.log_data_quality_check(
            p_run_id, v_entity.entity_name, 'duplicate_natural_keys',
            v_duplicate_rows, 'DQ-DUP-001',
            'Duplicate source natural keys in staging',
            jsonb_build_object('duplicate_rows', v_duplicate_rows)
        );

        IF v_null_rows > 0 THEN
            EXECUTE format(
                'INSERT INTO ccs.data_quality_rejected_row '
                '(run_id, entity_name, source_system, source_record_id, check_name, reason, row_payload) '
                'SELECT $1, %L, s.source_system, s.source_record_id, '
                '''null_required_fields'', ''required staging field is null'', to_jsonb(s) '
                'FROM staging.%I AS s WHERE s.etl_run_id = $1 AND (%s) '
                'ON CONFLICT (run_id, entity_name, source_system, source_record_id, check_name) '
                'DO UPDATE SET row_payload = EXCLUDED.row_payload, last_seen_at = clock_timestamp()',
                v_entity.entity_name, v_entity.table_name, v_entity.null_predicate
            ) USING p_run_id;
        END IF;

        IF v_duplicate_rows > 0 THEN
            EXECUTE format(
                'INSERT INTO ccs.data_quality_rejected_row '
                '(run_id, entity_name, source_system, source_record_id, check_name, reason, row_payload) '
                'SELECT $1, %L, s.source_system, s.source_record_id, '
                '''duplicate_natural_keys'', ''duplicate staging natural key'', to_jsonb(s) '
                'FROM staging.%I AS s '
                'JOIN (SELECT %s FROM staging.%I WHERE etl_run_id = $1 '
                'GROUP BY %s HAVING count(*) > 1) AS duplicates USING (%s) '
                'WHERE s.etl_run_id = $1 '
                'ON CONFLICT (run_id, entity_name, source_system, source_record_id, check_name) '
                'DO UPDATE SET row_payload = EXCLUDED.row_payload, last_seen_at = clock_timestamp()',
                v_entity.entity_name, v_entity.table_name, v_entity.natural_key,
                v_entity.table_name, v_entity.natural_key, v_entity.natural_key
            ) USING p_run_id;
        END IF;
    END LOOP;

    CALL ccs.log_data_quality_check(
        p_run_id, 'batch', 'row_count_reconciliation',
        CASE WHEN p_expected_staged_rows IS NULL THEN 0
             ELSE abs(p_expected_staged_rows - v_actual_rows) END,
        'DQ-COUNT-001',
        CASE WHEN p_expected_staged_rows IS NULL
             THEN 'Expected row count not supplied; reconciliation skipped'
             ELSE 'Compare extracted expected count with staged rows assigned to this run'
        END,
        jsonb_build_object('expected_rows', p_expected_staged_rows,
                           'actual_staged_rows', v_actual_rows)
    );

    FOR v_orphan IN
        SELECT * FROM (VALUES
            ('sales', 'stg_sales', 'orphan_customer_keys', 'stg_customers',
             'c.source_system = ''dms'' AND c.customer_id = s.customer_id'),
            ('sales', 'stg_sales', 'orphan_product_keys', 'stg_products',
             'p.source_system = ''dms'' AND p.product_id = s.product_id'),
            ('sales', 'stg_sales', 'orphan_warehouse_keys', 'stg_warehouses',
             'w.source_system = ''wms'' AND w.warehouse_id = s.warehouse_id'),
            ('deliveries', 'stg_deliveries', 'orphan_sales_lines', 'stg_sales',
             'line.source_system = ''oms'' AND line.order_id = s.order_id AND line.order_line_id = s.order_line_id')
        ) AS orphan_checks(entity_name, source_table, check_name, lookup_table, join_predicate)
    LOOP
        EXECUTE format(
            'SELECT count(*) FROM staging.%I AS s '
            'WHERE s.etl_run_id = $1 AND NOT EXISTS '
            '(SELECT 1 FROM staging.%I AS %s WHERE %s)',
            v_orphan.source_table,
            v_orphan.lookup_table,
            CASE v_orphan.lookup_table
                WHEN 'stg_customers' THEN 'c'
                WHEN 'stg_products' THEN 'p'
                WHEN 'stg_warehouses' THEN 'w'
                ELSE 'line'
            END,
            v_orphan.join_predicate
        )
        INTO v_orphan_rows USING p_run_id;

        CALL ccs.log_data_quality_check(
            p_run_id, v_orphan.entity_name, v_orphan.check_name,
            v_orphan_rows, 'DQ-ORPHAN-001',
            'Rows with unresolved staged natural-key references',
            jsonb_build_object('orphan_rows', v_orphan_rows)
        );

        IF v_orphan_rows > 0 THEN
            EXECUTE format(
                'INSERT INTO ccs.data_quality_rejected_row '
                '(run_id, entity_name, source_system, source_record_id, check_name, reason, row_payload) '
                'SELECT $1, %L, s.source_system, s.source_record_id, %L, '
                '''unresolved staged natural-key reference'', to_jsonb(s) '
                'FROM staging.%I AS s WHERE s.etl_run_id = $1 AND NOT EXISTS '
                '(SELECT 1 FROM staging.%I AS %s WHERE %s) '
                'ON CONFLICT (run_id, entity_name, source_system, source_record_id, check_name) '
                'DO UPDATE SET row_payload = EXCLUDED.row_payload, last_seen_at = clock_timestamp()',
                v_orphan.entity_name, v_orphan.check_name,
                v_orphan.source_table, v_orphan.lookup_table,
                CASE v_orphan.lookup_table
                    WHEN 'stg_customers' THEN 'c'
                    WHEN 'stg_products' THEN 'p'
                    WHEN 'stg_warehouses' THEN 'w'
                    ELSE 'line'
                END,
                v_orphan.join_predicate
            ) USING p_run_id;
        END IF;
    END LOOP;

    SELECT count(*) INTO v_rejected_rows
    FROM ccs.data_quality_rejected_row AS rejected
    WHERE rejected.run_id = p_run_id;
    CALL ccs.log_data_quality_check(
        p_run_id, 'batch', 'rejected_rows',
        v_rejected_rows, 'DQ-REJECT-001',
        'Rows quarantined by validation checks',
        jsonb_build_object('rejected_rows', v_rejected_rows)
    );

    SELECT EXISTS (
        SELECT 1 FROM ccs.data_quality_log AS quality
        WHERE quality.run_id = p_run_id
          AND quality.severity IN ('error', 'critical')
    ) INTO p_has_errors;
END
$$;

ALTER TABLE ccs.data_quality_rejected_row OWNER TO dba_admin;
REVOKE INSERT, UPDATE, DELETE ON staging.stg_customers,
    staging.stg_products,
    staging.stg_warehouses,
    staging.stg_sales,
    staging.stg_deliveries FROM PUBLIC;
GRANT INSERT, UPDATE ON staging.stg_customers,
    staging.stg_products,
    staging.stg_warehouses,
    staging.stg_sales,
    staging.stg_deliveries TO etl_service;
ALTER PROCEDURE ccs.log_data_quality_check(uuid, text, text, bigint, text, text, jsonb)
    OWNER TO dba_admin;
ALTER PROCEDURE ccs.record_rejected_row(uuid, text, text, text, text, text, jsonb)
    OWNER TO dba_admin;
ALTER PROCEDURE ccs.run_data_quality_checks(uuid, bigint, boolean)
    OWNER TO dba_admin;

REVOKE ALL ON TABLE ccs.data_quality_rejected_row FROM PUBLIC, etl_service;
GRANT SELECT ON TABLE ccs.data_quality_rejected_row TO etl_service;
GRANT ALL ON TABLE ccs.data_quality_rejected_row TO dba_admin;
REVOKE INSERT, UPDATE, DELETE ON ccs.data_quality_log FROM etl_service;
GRANT SELECT ON ccs.data_quality_log TO etl_service;

REVOKE ALL ON PROCEDURE ccs.log_data_quality_check(uuid, text, text, bigint, text, text, jsonb)
    FROM PUBLIC;
REVOKE ALL ON PROCEDURE ccs.record_rejected_row(uuid, text, text, text, text, text, jsonb)
    FROM PUBLIC;
REVOKE ALL ON PROCEDURE ccs.run_data_quality_checks(uuid, bigint, boolean)
    FROM PUBLIC;
GRANT EXECUTE ON PROCEDURE ccs.record_rejected_row(uuid, text, text, text, text, text, jsonb)
    TO etl_service, dba_admin;
GRANT EXECUTE ON PROCEDURE ccs.run_data_quality_checks(uuid, bigint, boolean)
    TO etl_service, dba_admin;

COMMIT;