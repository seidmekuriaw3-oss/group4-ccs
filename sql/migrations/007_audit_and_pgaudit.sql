BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM unnest(string_to_array(current_setting('shared_preload_libraries'), ',')) AS libraries(library_name)
        WHERE btrim(libraries.library_name) = 'pgaudit'
    ) THEN
        RAISE EXCEPTION 'pgaudit must be in shared_preload_libraries before applying migration 007'
            USING ERRCODE = '55000';
    END IF;
END
$$;

CREATE TABLE ccs.admin_action_audit (
    audit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    transaction_id xid8 NOT NULL DEFAULT pg_current_xact_id(),
    login_role name NOT NULL DEFAULT session_user,
    requested_role text,
    client_address inet,
    application_name text,
    command_tag text NOT NULL,
    object_type text,
    schema_name text,
    object_identity text,
    details jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX admin_action_audit_recorded_at_idx
    ON ccs.admin_action_audit (recorded_at DESC);
CREATE INDEX admin_action_audit_login_role_idx
    ON ccs.admin_action_audit (login_role, recorded_at DESC);

CREATE FUNCTION ccs.capture_ddl_audit()
RETURNS event_trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ccs
AS $$
DECLARE
    command record;
BEGIN
    FOR command IN SELECT * FROM pg_event_trigger_ddl_commands() LOOP
        INSERT INTO ccs.admin_action_audit (
            requested_role,
            client_address,
            application_name,
            command_tag,
            object_type,
            schema_name,
            object_identity,
            details
        )
        VALUES (
            NULLIF(current_setting('role', true), 'none'),
            inet_client_addr(),
            current_setting('application_name', true),
            tg_tag,
            command.object_type,
            command.schema_name,
            command.object_identity,
            jsonb_build_object('command_tag', command.command_tag)
        );
    END LOOP;
END
$$;

REVOKE ALL ON FUNCTION ccs.capture_ddl_audit() FROM PUBLIC;

CREATE EVENT TRIGGER ccs_audit_ddl
    ON ddl_command_end
    EXECUTE FUNCTION ccs.capture_ddl_audit();

REVOKE ALL ON ccs.admin_action_audit FROM PUBLIC, etl_service, analyst, exec_dashboard, ops_manager;
GRANT SELECT ON ccs.admin_action_audit TO dba_admin;

COMMIT;