CREATE SEQUENCE room_legacy_code_seq;

ALTER TABLE rooms
    ADD COLUMN code text DEFAULT ('R-LEGACY-' || lpad(nextval('room_legacy_code_seq')::text, 10, '0')),
    ADD COLUMN building text NOT NULL DEFAULT '未登记' CHECK (char_length(btrim(building)) BETWEEN 1 AND 30),
    ADD COLUMN floor integer NOT NULL DEFAULT 1 CHECK (floor BETWEEN -2 AND 30),
    ADD COLUMN room_type text NOT NULL DEFAULT 'STUDY_ROOM'
        CHECK (room_type IN ('STUDY_ROOM', 'CLASSROOM', 'LECTURE_HALL', 'OTHER')),
    ADD COLUMN capacity integer NOT NULL DEFAULT 1 CHECK (capacity BETWEEN 1 AND 500),
    ADD COLUMN seat_reservable boolean NOT NULL DEFAULT true,
    ADD COLUMN room_reservable boolean NOT NULL DEFAULT false,
    ADD COLUMN facilities text[] NOT NULL DEFAULT '{}'
        CHECK (facilities <@ ARRAY['PROJECTOR','AIR_CONDITIONER','WHITEBOARD','MICROPHONE','COMPUTER']::text[]);

-- Keep the requested prefix where it is unique. Existing demo IDs share the
-- same prefix, so reserve a disjoint sequence-backed format for collisions.
WITH prefixes AS (
    SELECT id, 'R-' || upper(regexp_replace(left(id, 8), '[^A-Za-z0-9-]', '-', 'g')) AS prefix
    FROM rooms
), ranked AS (
    SELECT id, prefix, row_number() OVER (PARTITION BY prefix ORDER BY id) AS rank
    FROM prefixes
)
UPDATE rooms AS room
SET code = CASE WHEN ranked.rank = 1 THEN ranked.prefix ELSE room.code END,
    capacity = greatest(1, least(500, (SELECT count(*) FROM seats WHERE room_id = room.id)))
FROM ranked WHERE room.id = ranked.id;

ALTER TABLE rooms
    ALTER COLUMN code SET NOT NULL,
    ADD CONSTRAINT rooms_code_format CHECK (code ~ '^[A-Z0-9-]{2,20}$'),
    ADD CONSTRAINT rooms_code_unique UNIQUE (code);
ALTER SEQUENCE room_legacy_code_seq OWNED BY rooms.code;

ALTER TABLE seats ADD COLUMN socket_type text;
UPDATE seats SET socket_type = CASE WHEN has_socket THEN 'FIXED' ELSE 'NONE' END;
ALTER TABLE seats
    ALTER COLUMN socket_type SET NOT NULL,
    ADD CONSTRAINT seats_socket_type_valid CHECK (socket_type IN ('NONE', 'FIXED', 'RAIL')),
    ADD CONSTRAINT seats_socket_columns_agree CHECK (has_socket = (socket_type <> 'NONE'));

-- A compatible application rollback can still write the former boolean.
CREATE FUNCTION sync_seat_socket_columns() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.socket_type IS NULL THEN
        NEW.socket_type := CASE WHEN NEW.has_socket THEN 'FIXED' ELSE 'NONE' END;
    ELSIF TG_OP = 'UPDATE' THEN
        IF NEW.socket_type = OLD.socket_type AND NEW.has_socket <> OLD.has_socket THEN
            NEW.socket_type := CASE WHEN NEW.has_socket THEN 'FIXED' ELSE 'NONE' END;
        END IF;
    END IF;
    NEW.has_socket := NEW.socket_type <> 'NONE';
    RETURN NEW;
END;
$$;

CREATE TRIGGER seats_sync_socket_columns
BEFORE INSERT OR UPDATE OF socket_type, has_socket ON seats
FOR EACH ROW EXECUTE FUNCTION sync_seat_socket_columns();
