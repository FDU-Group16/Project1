CREATE TABLE audit_events (
    event_id text PRIMARY KEY CHECK (char_length(trim(event_id)) BETWEEN 1 AND 128),
    occurred_at timestamptz NOT NULL,
    source_system text NOT NULL CHECK (source_system IN ('D', 'M1', 'M2', 'M3')),
    actor_type text NOT NULL CHECK (actor_type IN ('USER', 'SYSTEM', 'SERVICE')),
    actor_id text NOT NULL CHECK (char_length(trim(actor_id)) BETWEEN 1 AND 128),
    actor_display_name text,
    action text NOT NULL CHECK (char_length(trim(action)) BETWEEN 1 AND 128),
    target_type text NOT NULL CHECK (char_length(trim(target_type)) BETWEEN 1 AND 64),
    target_id text NOT NULL CHECK (char_length(trim(target_id)) BETWEEN 1 AND 128),
    target_code text,
    result text NOT NULL CHECK (result IN ('SUCCESS', 'FAILURE')),
    detail jsonb NOT NULL DEFAULT '{}'::jsonb,
    trace_id text,
    received_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX audit_events_occurred_at_idx ON audit_events (occurred_at DESC);
CREATE INDEX audit_events_target_idx ON audit_events (target_type, target_id);
CREATE INDEX audit_events_actor_id_idx ON audit_events (actor_id);

CREATE OR REPLACE FUNCTION forbid_audit_events_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only: % is forbidden', TG_OP
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER audit_events_no_update_delete
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW
EXECUTE FUNCTION forbid_audit_events_mutation();
