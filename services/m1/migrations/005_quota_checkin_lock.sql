-- Existing reservations retain their recorded durations.
UPDATE settings SET max_reservation_hours = 8 WHERE max_reservation_hours > 8;
ALTER TABLE settings
    ADD CONSTRAINT settings_max_hours_v1 CHECK (max_reservation_hours BETWEEN 1 AND 8),
    ADD COLUMN booking_horizon_days integer NOT NULL DEFAULT 7 CHECK (booking_horizon_days BETWEEN 1 AND 14),
    ADD COLUMN max_upcoming_reservations integer NOT NULL DEFAULT 3 CHECK (max_upcoming_reservations BETWEEN 1 AND 10);
CREATE INDEX reservations_upcoming_user_idx ON reservations(user_id, starts_at) WHERE status = 'RESERVED';

CREATE TABLE reservation_checkin_attempts (
    reservation_id text PRIMARY KEY REFERENCES reservations(id) ON DELETE CASCADE,
    failed_at timestamptz[] NOT NULL CHECK (cardinality(failed_at) BETWEEN 1 AND 5),
    locked_until timestamptz
);
