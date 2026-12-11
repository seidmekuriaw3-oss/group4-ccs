BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS etl_run_one_active_pipeline_source_uq
    ON ccs.etl_run_log (pipeline_name, source_system)
    WHERE status IN ('queued', 'running');

CREATE OR REPLACE PROCEDURE ccs.begin_etl_run(
    IN p_pipeline_name text,
    IN p_source_system text,
    INOUT p_run_id uuid,
    IN p_trace_id text DEFAULT NULL
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
DECLARE
    v_run ccs.etl_run_log%ROWTYPE;
BEGIN
    IF nullif(btrim(p_pipeline_name), '') IS NULL THEN
        RAISE EXCEPTION 'pipeline_name must not be empty' USING ERRCODE = '22023';
    END IF;
    IF p_source_system IS NULL OR p_source_system NOT IN ('dms', 'oms', 'wms') THEN
        RAISE EXCEPTION 'unsupported source_system: %', p_source_system USING ERRCODE = '22023';
    END IF;
    IF p_run_id IS NULL THEN
        p_run_id := gen_random_uuid();
    END IF;

    INSERT INTO ccs.etl_run_log (
        run_id, pipeline_name, source_system, status, started_at, trace_id
    )
    VALUES (
        p_run_id, btrim(p_pipeline_name), p_source_system, 'running',
        clock_timestamp(), p_trace_id
    )
    ON CONFLICT (run_id) DO NOTHING;

    SELECT *
    INTO v_run
    FROM ccs.etl_run_log
    WHERE run_id = p_run_id
    FOR UPDATE;

    IF v_run.pipeline_name <> btrim(p_pipeline_name)
       OR v_run.source_system <> p_source_system THEN
        RAISE EXCEPTION 'run_id % belongs to a different pipeline or source', p_run_id
            USING ERRCODE = '23505';
    END IF;

    IF v_run.status = 'running' THEN
        RETURN;
    ELSIF v_run.status = 'queued' THEN
        UPDATE ccs.etl_run_log
        SET status = 'running',
            started_at = clock_timestamp(),
            trace_id = coalesce(p_trace_id, trace_id)
        WHERE run_id = p_run_id;
        RETURN;
    END IF;

    RAISE EXCEPTION 'run_id % is terminal with status %; use a new run_id to retry',
        p_run_id, v_run.status USING ERRCODE = '55000';
END
$$;

CREATE OR REPLACE PROCEDURE ccs.complete_etl_run(
    IN p_run_id uuid,
    IN p_rows_extracted bigint,
    IN p_rows_loaded bigint,
    IN p_watermark jsonb DEFAULT NULL
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
DECLARE
    v_run ccs.etl_run_log%ROWTYPE;
    v_old_watermark jsonb;
    v_new_watermark jsonb;
    v_old_timestamp timestamptz;
    v_new_timestamp timestamptz;
    v_old_record_id text;
    v_new_record_id text;
    v_watermark_exists boolean;
BEGIN
    IF p_rows_extracted IS NULL OR p_rows_loaded IS NULL
       OR p_rows_extracted < 0 OR p_rows_loaded < 0 THEN
        RAISE EXCEPTION 'row counts must be non-negative integers' USING ERRCODE = '22023';
    END IF;

    SELECT *
    INTO v_run
    FROM ccs.etl_run_log
    WHERE run_id = p_run_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'unknown ETL run_id %', p_run_id USING ERRCODE = 'P0002';
    END IF;

    IF v_run.status = 'succeeded' THEN
        IF v_run.rows_extracted = p_rows_extracted
           AND v_run.rows_loaded = p_rows_loaded THEN
            RETURN;
        END IF;
        RAISE EXCEPTION 'completed run % cannot be changed', p_run_id USING ERRCODE = '55000';
    ELSIF v_run.status <> 'running' THEN
        RAISE EXCEPTION 'run % cannot complete from status %', p_run_id, v_run.status
            USING ERRCODE = '55000';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM ccs.data_quality_log AS quality
        WHERE quality.run_id = p_run_id
          AND quality.severity IN ('error', 'critical')
    ) THEN
        RAISE EXCEPTION 'run % has unresolved data-quality errors', p_run_id
            USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM ccs.data_quality_rejected_row AS rejected
        WHERE rejected.run_id = p_run_id
    ) THEN
        RAISE EXCEPTION 'run % has quarantined rows and cannot be marked successful', p_run_id
            USING ERRCODE = '23514';
    END IF;

    PERFORM pg_advisory_xact_lock(
        hashtextextended(v_run.pipeline_name || ':' || v_run.source_system, 0)
    );

    SELECT watermark_value
    INTO v_old_watermark
    FROM ccs.etl_watermark
    WHERE pipeline_name = v_run.pipeline_name
      AND source_system = v_run.source_system
    FOR UPDATE;
    v_watermark_exists := FOUND;

    IF p_watermark IS NOT NULL THEN
        IF jsonb_typeof(p_watermark) <> 'object'
           OR nullif(btrim(p_watermark ->> 'ingested_at'), '') IS NULL
           OR nullif(btrim(p_watermark ->> 'source_system'), '') IS NULL
           OR nullif(btrim(p_watermark ->> 'source_record_id'), '') IS NULL
           OR (p_watermark ->> 'ingested_at') !~ '([zZ]|[+-][0-9]{2}(:?[0-9]{2})?)$' THEN
            RAISE EXCEPTION 'watermark must contain ingested_at, source_system, and source_record_id'
                USING ERRCODE = '22023';
        END IF;
        IF p_watermark ->> 'source_system' <> v_run.source_system THEN
            RAISE EXCEPTION 'watermark source_system does not match the ETL run'
                USING ERRCODE = '22023';
        END IF;

        BEGIN
            v_new_timestamp := (p_watermark ->> 'ingested_at')::timestamptz;
        EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow THEN
            RAISE EXCEPTION 'watermark ingested_at must be a valid timestamptz'
                USING ERRCODE = '22007';
        END;
        v_new_record_id := p_watermark ->> 'source_record_id';

        IF v_watermark_exists AND v_old_watermark <> '{}'::jsonb THEN
            IF nullif(btrim(v_old_watermark ->> 'ingested_at'), '') IS NULL
               OR nullif(btrim(v_old_watermark ->> 'source_record_id'), '') IS NULL
               OR v_old_watermark ->> 'source_system' <> v_run.source_system THEN
                RAISE EXCEPTION 'stored watermark is malformed for pipeline %',
                    v_run.pipeline_name USING ERRCODE = '22023';
            END IF;
            BEGIN
                v_old_timestamp := (v_old_watermark ->> 'ingested_at')::timestamptz;
            EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow THEN
                RAISE EXCEPTION 'stored watermark timestamp is malformed for pipeline %',
                    v_run.pipeline_name USING ERRCODE = '22023';
            END;
            v_old_record_id := v_old_watermark ->> 'source_record_id';

            IF (v_new_timestamp, v_new_record_id) < (v_old_timestamp, v_old_record_id) THEN
                RAISE EXCEPTION 'watermark regression is not allowed for pipeline %',
                    v_run.pipeline_name USING ERRCODE = '23514';
            END IF;
        END IF;
        v_new_watermark := p_watermark;
    ELSE
        v_new_watermark := coalesce(v_old_watermark, '{}'::jsonb);
    END IF;

    INSERT INTO ccs.etl_watermark (
        pipeline_name, source_system, watermark_value, updated_at, last_successful_run_id
    )
    VALUES (
        v_run.pipeline_name, v_run.source_system, v_new_watermark,
        clock_timestamp(), p_run_id
    )
    ON CONFLICT (pipeline_name, source_system) DO UPDATE
    SET watermark_value = EXCLUDED.watermark_value,
        updated_at = EXCLUDED.updated_at,
        last_successful_run_id = EXCLUDED.last_successful_run_id;

    UPDATE ccs.etl_run_log
    SET status = 'succeeded',
        finished_at = clock_timestamp(),
        rows_extracted = p_rows_extracted,
        rows_loaded = p_rows_loaded,
        error_code = NULL,
        error_detail = NULL
    WHERE run_id = p_run_id;
END
$$;

CREATE OR REPLACE PROCEDURE ccs.fail_etl_run(
    IN p_run_id uuid,
    IN p_error_code text,
    IN p_error_detail text DEFAULT NULL,
    IN p_rows_extracted bigint DEFAULT 0,
    IN p_rows_loaded bigint DEFAULT 0,
    IN p_terminal_status text DEFAULT 'failed'
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
DECLARE
    v_run ccs.etl_run_log%ROWTYPE;
BEGIN
    IF nullif(btrim(p_error_code), '') IS NULL
       OR p_rows_extracted IS NULL OR p_rows_loaded IS NULL
       OR p_rows_extracted < 0 OR p_rows_loaded < 0
       OR p_terminal_status IS NULL
       OR p_terminal_status NOT IN ('failed', 'partial') THEN
        RAISE EXCEPTION 'invalid failure details or terminal status' USING ERRCODE = '22023';
    END IF;

    SELECT *
    INTO v_run
    FROM ccs.etl_run_log
    WHERE run_id = p_run_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'unknown ETL run_id %', p_run_id USING ERRCODE = 'P0002';
    END IF;

    IF v_run.status IN ('failed', 'partial') THEN
        IF v_run.status = p_terminal_status AND v_run.error_code = btrim(p_error_code) THEN
            RETURN;
        END IF;
        RAISE EXCEPTION 'terminal run % cannot be changed', p_run_id USING ERRCODE = '55000';
    ELSIF v_run.status <> 'running' THEN
        RAISE EXCEPTION 'run % cannot fail from status %', p_run_id, v_run.status
            USING ERRCODE = '55000';
    END IF;

    UPDATE ccs.etl_run_log
    SET status = p_terminal_status,
        finished_at = clock_timestamp(),
        rows_extracted = p_rows_extracted,
        rows_loaded = p_rows_loaded,
        error_code = btrim(p_error_code),
        error_detail = p_error_detail
    WHERE run_id = p_run_id;
END
$$;

ALTER PROCEDURE ccs.begin_etl_run(text, text, uuid, text) OWNER TO dba_admin;
ALTER PROCEDURE ccs.complete_etl_run(uuid, bigint, bigint, jsonb) OWNER TO dba_admin;
ALTER PROCEDURE ccs.fail_etl_run(uuid, text, text, bigint, bigint, text) OWNER TO dba_admin;

REVOKE ALL ON PROCEDURE ccs.begin_etl_run(text, text, uuid, text) FROM PUBLIC;
REVOKE ALL ON PROCEDURE ccs.complete_etl_run(uuid, bigint, bigint, jsonb) FROM PUBLIC;
REVOKE ALL ON PROCEDURE ccs.fail_etl_run(uuid, text, text, bigint, bigint, text) FROM PUBLIC;

GRANT EXECUTE ON PROCEDURE ccs.begin_etl_run(text, text, uuid, text) TO etl_service, dba_admin;
GRANT EXECUTE ON PROCEDURE ccs.complete_etl_run(uuid, bigint, bigint, jsonb) TO etl_service, dba_admin;
GRANT EXECUTE ON PROCEDURE ccs.fail_etl_run(uuid, text, text, bigint, bigint, text) TO etl_service, dba_admin;
REVOKE INSERT, UPDATE, DELETE ON ccs.etl_run_log, ccs.etl_watermark FROM etl_service;
GRANT SELECT ON ccs.etl_run_log, ccs.etl_watermark TO etl_service;
GRANT SELECT ON warehouse.dim_time TO etl_service;

COMMIT;