-- Block TRUNCATE on audit_events in addition to row-level UPDATE/DELETE triggers (D-04-01-R5).
CREATE TRIGGER audit_events_no_truncate
BEFORE TRUNCATE ON audit_events
FOR EACH STATEMENT
EXECUTE FUNCTION forbid_audit_events_mutation();
