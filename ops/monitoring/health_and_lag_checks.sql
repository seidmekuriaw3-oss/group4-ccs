\set ON_ERROR_STOP on

\echo 'PostgreSQL and timezone'
SELECT current_timestamp AT TIME ZONE 'UTC' AS checked_at_utc,
       current_setting('TimeZone') AS session_timezone,
       current_setting('server_version') AS server_version,
       pg_is_in_recovery() AS is_in_recovery;

\echo 'WAL archiver health'
SELECT archived_count,
       last_archived_wal,
       last_archived_time,
       failed_count,
       last_failed_wal,
       last_failed_time,
       stats_reset
FROM pg_stat_archiver;

\echo 'WAL generation and write statistics'
SELECT wal_records,
       wal_fpi,
       pg_size_pretty(wal_bytes) AS wal_bytes_since_reset,
       wal_buffers_full,
       stats_reset
FROM pg_stat_wal;

\echo 'Streaming replication status (empty when no standby is connected)'
SELECT application_name,
       client_addr,
       state,
       sync_state,
       write_lag,
       flush_lag,
       replay_lag,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)::bigint AS replay_lag_bytes
FROM pg_stat_replication;

\echo 'ETL pipeline freshness (metadata only; no watermark payloads)'
SELECT pipeline_name,
       source_system,
       watermark_updated_at,
       latest_run_status,
       latest_run_finished_at,
       health_status
FROM ccs.get_pipeline_health(interval '15 minutes')
ORDER BY pipeline_name, source_system;

\echo 'Recent data-quality failures'
SELECT entity_name,
       check_name,
       severity,
       error_code,
       rejected_count,
       recorded_at
FROM ccs.data_quality_log
WHERE severity IN ('error', 'critical')
  AND recorded_at >= current_timestamp - interval '24 hours'
ORDER BY recorded_at DESC
LIMIT 100;

\echo 'Default partition row counts'
SELECT 'warehouse.fact_sales_default' AS relation,
       count(*) AS rows
FROM warehouse.fact_sales_default
UNION ALL
SELECT 'warehouse.fact_deliveries_default',
       count(*)
FROM warehouse.fact_deliveries_default;