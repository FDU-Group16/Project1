-- D-03 通知（需求 D-03-01～D-03-03）：站内信与各渠道投递记录。
-- 与 D-01 的 users 表不建外键，子域之间只通过查询关联。
CREATE TABLE notifications (
    id text PRIMARY KEY,
    event_id text NOT NULL UNIQUE CHECK (char_length(event_id) BETWEEN 1 AND 128),
    recipient_id text NOT NULL CHECK (char_length(recipient_id) BETWEEN 1 AND 128),
    category text NOT NULL,
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 60),
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 500),
    link text CHECK (link IS NULL OR (link LIKE '/%' AND link NOT LIKE '//%')),
    source_system text NOT NULL CHECK (source_system IN ('D', 'M1', 'M2', 'M3')),
    source_ref text,
    in_app boolean NOT NULL,
    payload_digest text NOT NULL,
    created_at timestamptz NOT NULL,
    read_at timestamptz
);
CREATE INDEX notifications_inbox_idx ON notifications (recipient_id, created_at DESC) WHERE in_app;
CREATE INDEX notifications_unread_idx ON notifications (recipient_id) WHERE in_app AND read_at IS NULL;

CREATE TABLE notification_deliveries (
    id text PRIMARY KEY,
    notification_id text NOT NULL REFERENCES notifications(id),
    channel text NOT NULL CHECK (channel IN ('IN_APP', 'EMAIL')),
    status text NOT NULL CHECK (status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    next_attempt_at timestamptz,
    last_error text,
    sent_at timestamptz,
    UNIQUE (notification_id, channel)
);
CREATE INDEX notification_deliveries_due_idx ON notification_deliveries (next_attempt_at) WHERE status = 'PENDING';
