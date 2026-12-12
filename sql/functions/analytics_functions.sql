BEGIN;

CREATE OR REPLACE FUNCTION ccs.fulfillment_minutes(
    p_shipped_at timestamptz,
    p_delivered_at timestamptz
)
RETURNS numeric
LANGUAGE plpgsql
IMMUTABLE
PARALLEL SAFE
AS $$
BEGIN
    IF p_shipped_at IS NULL OR p_delivered_at IS NULL THEN
        RETURN NULL;
    END IF;
    IF p_delivered_at < p_shipped_at THEN
        RAISE EXCEPTION 'delivered_at must not precede shipped_at'
            USING ERRCODE = '22007';
    END IF;
    RETURN round(extract(epoch FROM (p_delivered_at - p_shipped_at)) / 60.0, 2);
END
$$;

CREATE OR REPLACE FUNCTION ccs.get_watermark_status(
    p_pipeline_name text,
    p_source_system text,
    p_stale_after interval DEFAULT interval '15 minutes'
)
RETURNS TABLE (
    pipeline_name text,
    source_system text,
    watermark_value jsonb,
    watermark_updated_at timestamptz,
    last_successful_run_id uuid,
    latest_run_status text,
    latest_run_finished_at timestamptz,
    age_seconds numeric,
    is_stale boolean,
    health_status text
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
BEGIN
    IF p_stale_after IS NULL OR p_stale_after <= interval '0 seconds' THEN
        RAISE EXCEPTION 'stale_after must be a positive interval' USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH latest AS (
        SELECT run.status, run.finished_at
        FROM ccs.etl_run_log AS run
        WHERE run.pipeline_name = p_pipeline_name
          AND run.source_system = p_source_system
        ORDER BY run.started_at DESC, run.run_id DESC
        LIMIT 1
    )
    SELECT
        p_pipeline_name,
        p_source_system,
        watermark.watermark_value,
        watermark.updated_at,
        watermark.last_successful_run_id,
        latest.status,
        latest.finished_at,
        CASE WHEN watermark.updated_at IS NULL THEN NULL
             ELSE extract(epoch FROM (statement_timestamp() - watermark.updated_at))
        END,
        watermark.updated_at IS NULL
            OR statement_timestamp() - watermark.updated_at > p_stale_after,
        CASE
            WHEN latest.status IN ('failed', 'partial') THEN latest.status
            WHEN watermark.updated_at IS NULL THEN 'no_watermark'
            WHEN statement_timestamp() - watermark.updated_at > p_stale_after THEN 'stale'
            ELSE 'healthy'
        END
    FROM (SELECT 1) AS singleton
    LEFT JOIN ccs.etl_watermark AS watermark
      ON watermark.pipeline_name = p_pipeline_name
     AND watermark.source_system = p_source_system
    LEFT JOIN latest ON true;
END
$$;

CREATE OR REPLACE FUNCTION ccs.get_pipeline_health(
    p_stale_after interval DEFAULT interval '15 minutes'
)
RETURNS TABLE (
    pipeline_name text,
    source_system text,
    watermark_updated_at timestamptz,
    latest_run_status text,
    latest_run_finished_at timestamptz,
    health_status text
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
BEGIN
    IF p_stale_after IS NULL OR p_stale_after <= interval '0 seconds' THEN
        RAISE EXCEPTION 'stale_after must be a positive interval' USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH latest AS (
        SELECT DISTINCT ON (run.pipeline_name, run.source_system)
            run.pipeline_name,
            run.source_system,
            run.status,
            run.finished_at
        FROM ccs.etl_run_log AS run
        ORDER BY run.pipeline_name, run.source_system,
                 run.started_at DESC, run.run_id DESC
    )
    SELECT
        coalesce(watermark.pipeline_name, latest.pipeline_name),
        coalesce(watermark.source_system, latest.source_system),
        watermark.updated_at,
        latest.status,
        latest.finished_at,
        CASE
            WHEN latest.status IN ('failed', 'partial') THEN latest.status
            WHEN watermark.updated_at IS NULL THEN 'no_watermark'
            WHEN statement_timestamp() - watermark.updated_at > p_stale_after THEN 'stale'
            ELSE 'healthy'
        END
    FROM ccs.etl_watermark AS watermark
    FULL JOIN latest
      ON latest.pipeline_name = watermark.pipeline_name
     AND latest.source_system = watermark.source_system
    ORDER BY 1, 2;
END
$$;

CREATE OR REPLACE FUNCTION ccs.get_pipeline_runs(
    p_limit integer DEFAULT 20
)
RETURNS TABLE (
    run_id uuid,
    pipeline_name text,
    source_system text,
    status text,
    started_at timestamptz,
    finished_at timestamptz,
    rows_extracted bigint,
    rows_loaded bigint,
    error_code text,
    quality_error_count bigint,
    quarantined_row_count bigint
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
BEGIN
    IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
        RAISE EXCEPTION 'limit must be between 1 and 100'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    SELECT
        run.run_id,
        run.pipeline_name,
        run.source_system,
        run.status,
        run.started_at,
        run.finished_at,
        run.rows_extracted,
        run.rows_loaded,
        run.error_code,
        count(DISTINCT quality.quality_log_id)
            FILTER (WHERE quality.severity IN ('error', 'critical')),
        count(DISTINCT rejected.rejected_row_id)
    FROM ccs.etl_run_log AS run
    LEFT JOIN ccs.data_quality_log AS quality
      ON quality.run_id = run.run_id
    LEFT JOIN ccs.data_quality_rejected_row AS rejected
      ON rejected.run_id = run.run_id
    GROUP BY run.run_id, run.pipeline_name, run.source_system, run.status,
             run.started_at, run.finished_at, run.rows_extracted,
             run.rows_loaded, run.error_code
    ORDER BY run.started_at DESC, run.run_id DESC
    LIMIT p_limit;
END
$$;

CREATE OR REPLACE FUNCTION ccs.get_customer_history(
    p_customer_key bigint
)
RETURNS TABLE (
    customer_key bigint,
    effective_from timestamptz,
    effective_to timestamptz,
    is_current boolean
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
BEGIN
    IF p_customer_key IS NULL OR p_customer_key < 1 THEN
        RAISE EXCEPTION 'customer_key must be a positive integer'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    SELECT
        customer.customer_key,
        customer.effective_from,
        customer.effective_to,
        customer.is_current
    FROM warehouse.dim_customer AS customer
    WHERE customer.customer_key = p_customer_key
    ORDER BY customer.effective_from;
END
$$;

ALTER FUNCTION ccs.fulfillment_minutes(timestamptz, timestamptz) OWNER TO dba_admin;
ALTER FUNCTION ccs.get_watermark_status(text, text, interval) OWNER TO dba_admin;
ALTER FUNCTION ccs.get_pipeline_health(interval) OWNER TO dba_admin;
ALTER FUNCTION ccs.get_pipeline_runs(integer) OWNER TO dba_admin;
ALTER FUNCTION ccs.get_customer_history(bigint) OWNER TO dba_admin;

REVOKE ALL ON FUNCTION ccs.fulfillment_minutes(timestamptz, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccs.get_watermark_status(text, text, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccs.get_pipeline_health(interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccs.get_pipeline_runs(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION ccs.get_customer_history(bigint) FROM PUBLIC;

GRANT USAGE ON SCHEMA ccs TO analyst, exec_dashboard, ops_manager;
GRANT EXECUTE ON FUNCTION ccs.fulfillment_minutes(timestamptz, timestamptz)
    TO dba_admin, etl_service, analyst, exec_dashboard, ops_manager;
GRANT EXECUTE ON FUNCTION ccs.get_watermark_status(text, text, interval)
    TO dba_admin, etl_service;
GRANT EXECUTE ON FUNCTION ccs.get_pipeline_health(interval)
    TO dba_admin, etl_service, analyst, exec_dashboard, ops_manager;
GRANT EXECUTE ON FUNCTION ccs.get_pipeline_runs(integer)
    TO dba_admin, etl_service, analyst, exec_dashboard, ops_manager;
GRANT EXECUTE ON FUNCTION ccs.get_customer_history(bigint)
    TO dba_admin, analyst, exec_dashboard, ops_manager;

COMMIT;