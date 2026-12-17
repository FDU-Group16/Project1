# M1 public API v1.1.0

2026-12-17 compatibility note (CR-003, pending review): typed check-in, room lookup and scan confirmation use [start−15m, start+15m). The first checkedInAt may precede startsAt. The reserved seat interval still begins at startsAt.

2026-12-14 additions and check-in error refinement, pending affected-owner review.

All endpoints require `Authorization: Bearer <D identity token>`. The identity adapter verifies every bearer with D `/api/v1/auth/me`. Responses include `X-Dependency-Mode: real`. Errors use Problem Details `{type,title,status,code,detail}`. Missing identity is 401; permission mismatch 403; missing resource 404; conflicts 409; invalid input 422; unavailable dependencies/configuration 503. APIs accept only UTC RFC3339 timestamps ending in `Z` (fractional seconds up to six digits). Intervals are half-open.

| Method/path | Input | Output / permission |
| --- | --- | --- |
| GET `/api/v1/seats` | required startsAt, endsAt; optional socket (ANY, ANY_SOCKET, FIXED, RAIL), hasSocket boolean, roomId, building | `{items:[{id,roomId,roomName,number,hasSocket,socketType,departmentId,building,roomCode,openHour,closeHour}],userConflict,conflict?}`; seat:reserve; only authorized, active, available, open and unoccupied seats; empty if the caller already has an overlapping active reservation |
| GET `/api/v1/settings` | — | `{maxReservationHours,bookingHorizonDays,maxUpcomingReservations}`; any authenticated identity |
| PUT `/api/v1/settings` | one or more of `maxReservationHours` (1–8), `bookingHorizonDays` (1–14), `maxUpcomingReservations` (1–10) | effective settings; `config:manage`; out-of-range value returns 422 `SETTING_OUT_OF_RANGE` |
| POST `/api/v1/reservations` | `{roomId,seatId,startsAt,endsAt}` and mandatory Idempotency-Key (1..128 characters) | reservation; seat:reserve; idempotent by user+key; changed payload 409; reached upcoming quota returns 409 `RESERVATION_QUOTA_EXCEEDED` |
| GET `/api/v1/reservations` | scope=current\|history (default current), offset>=0, limit=1..100 | `{items:[reservation],total}`; only caller's reservations |
| GET `/api/v1/reservations/{id}` | — | caller-owned reservation |
| POST `/api/v1/reservations/{id}/cancel` | — | caller-owned RESERVED reservation before start; repeated cancellation is idempotent |
| POST `/api/v1/reservations/{id}/check-in` | `{code}` | caller-owned reservation; only `[start−15m,start+15m)` and correct current room daily code; lock returns 429 `CHECKIN_LOCKED` |
| POST `/api/v1/reservations/{id}/rebook` | `{startsAt,endsAt}` and mandatory Idempotency-Key | new reservation of the same seat; applies current authorization/availability/conflict limits |
| GET `/api/v1/check-in` | required roomId only, never code | caller’s matching reservation in the server-side window, seat:reserve. No state change. Otherwise 404 `NO_RESERVATION_TO_CHECK_IN` |
| POST `/api/v1/check-in` | `{roomId,code}` after user confirmation | same response and limits as reservation check-in, seat:reserve. 404 `NO_RESERVATION_TO_CHECK_IN` if no matching personal reservation in this room and window |
| GET `/api/v1/breaches/summary` | — | `{last30Days,total}` for the caller, seat:reserve |
| GET `/api/v1/breaches` | offset>=0, limit=1..100 | `{items:[{id,reservationId,roomId,roomName,seatId,seatNumber,reason,occurredAt}],total}`; caller only |
| GET `/api/v1/operations` | required startsAt, endsAt | `{startsAt,endsAt,totals,rooms:[{roomId,roomName,...counts,seats:[{seatId,seatNumber,...counts}]}]}`; operations:read or room:manage |
| GET `/api/v1/rooms/{roomId}/check-in-code` | — | `{roomId,roomName,date,code,expiresAt}`; room:manage; daily Asia/Shanghai code |
| GET `/api/v1/rooms/{roomId}/provenance` | offset>=0, limit=1..100 | `{items:[{id,sourceSystem,sourceId,roomId,action,createdAt,detail}],total}`; operations:read or room:manage |

Reservation fields: `id,userId,roomId,roomName,seatId,seatNumber,startsAt,endsAt,status,createdAt,checkedInAt,dependencyMode`. `status` is RESERVED, CHECKED_IN, CANCELLED, NO_SHOW or COMPLETED. Effective COMPLETED is reported when a checked-in reservation ends. Current includes future and running RESERVED/CHECKED_IN; history includes ended and cancelled/no-show records. On a waived NO_SHOW the owner-only detail also returns `waiverReason: WAIVED_ROOM_UNDER_REPAIR`. Names are booking-time snapshots for stable history. An unconfirmed reservation at start+15m no longer blocks seats, even before the scheduler processes it; the next scheduler/consumer pass persists the attendance outcome and outbox events exactly once.

Reservations and search require whole-hour boundaries, future starts, a positive duration <= configured maximum (default 4h), and start/end within `bookingHorizonDays` (default 7). A user can hold up to `maxUpcomingReservations` future RESERVED reservations (default 3). An idempotent replay does not consume another slot. A user may not hold overlapping active reservations across rooms. Opening hours use Asia/Shanghai with D's `openHour`, `closeHour` and `weekdays` (Monday=0); the complete interval must fit one opening day. The `socket` filter takes precedence over the legacy `hasSocket` boolean. Legacy `true` selects FIXED and RAIL, while `false` selects NONE. Room or seat deactivation prevents new reservations; existing reservations remain historical facts.

Counts are `reservations` (all overlapping reservations), `checkedIn` (checked-in or completed), `cancelled`, `noShows`, `reservedHours` (clipped overlap hours of active/completed reservations; excludes cancellations/no-shows). Metrics count facts rather than promise occupancy or attendance; no student identifiers are returned. Time ranges may cover at most 366 days.

Daily codes require a configured `M1_CHECKIN_SECRET` of at least 32 characters. Code exposure requires room:manage and is audited. Server time controls check-in and expiry. The manual endpoint reports HTTP 409 with `CHECKIN_NOT_OPEN` before the window or `CHECKIN_CLOSED` at or after its end (previously a single `CHECKIN_WINDOW_CLOSED` code). Five failed attempts within ten minutes lock the reservation for ten minutes, subject to its existing check-in deadline. The code is shared by a room for the calendar day and is not proof of physical presence; stronger anti-proxy attendance requires a later approved design.

Scheduler: durable reservation state plus unique event keys supports restart/retry. Reminder events are scheduled at start−15m and start+10m; at start+15m a still-unconfirmed reservation becomes NO_SHOW, releases availability, records one breach unless waived for repair and queues a cancellation notification. Before each delivery/retry, reminder eligibility is rechecked against current reservation state and time under the same reservation locks. Pending reminders become SUPPRESSED after cancellation, check-in or their delivery window; NO_SHOW and audit events remain eligible. Catch-up after downtime skips obsolete reminders: the first is emitted only before start, the second only before the no-show deadline; at or after the deadline only the no-show event is created. Consumers must deduplicate `eventId`. Real D notification/audit calls use the outbox, expose delivery failures, retry with capped backoff, and never silently claim simulated success. D `accepted` persists as ACCEPTED (not delivered); only D `delivered` persists as DELIVERED.

M2/M3 writeback remains defined by `m1-room-blocks.openapi.json`. M2 ACTIVE overlapping an existing active personal reservation returns 409 without changing prior state. M3 ACTIVE retains existing reservations and prevents new bookings. Restrictions are a union of sources; releases preserve revision tombstones. Source provenance is retained for M1 and accepted M2/M3 changes.

## D dependencies

- [D-01 v1.0.0](d-identity.openapi.json) verifies the caller token at `GET /api/v1/auth/me`. The consumer validates the returned ID, department and permissions.
- [D-02 v1.0.0](d-master-data.openapi.json) serves the room and seat directory with the `D_M1_TOKEN` credential. A malformed room or seat response returns 503. Responses may add fields without breaking this consumer.
- [D-03 v1.0.0](d-notifications.openapi.json) accepts `POST /internal/v1/notifications` using `D_NOTIFICATION_TOKEN`. M1 sends `eventId,recipientId,category,title,body,link,sourceSystem,sourceRef`. Stable IDs use `<reservationId>:<kind>` except repair notices which use `<reservationId>:ROOM_UNDER_REPAIR:<SHA256(workOrderId)>`. The categories are `M1_REMINDER_BEFORE_START`, `M1_REMINDER_CHECKIN`, `M1_NO_SHOW`, `M1_ROOM_UNDER_REPAIR` and `M1_BREACH_WARNING`. Links point to the reservation. Messages omit check-in codes.
- [D-04 v1.0.0](d-audit.openapi.json) accepts `POST /internal/v1/audit-events` using `D_AUDIT_TOKEN`. M1 writes the structured actor and target and keeps the triggering service in the detail. Payload creation shares the business transaction, and delivery preserves the stored event ID.

M1 validates the provider receipt `{eventId,status}` against the submitted event. `accepted` acknowledges durable receipt. Retry delays are 1, 5, 30, 120 and 600 seconds. D-03 `RECIPIENT_INVALID` terminates delivery for the affected recipient.

## M1 1.1.0 additions

- An overlapping booking by the caller returns an empty items array, userConflict=true and conflict={id,roomName,seatNumber,startsAt,endsAt} for their own booking. No other account's booking is returned. A specifically selected, visible room outside its opening hours yields 422 OUTSIDE_OPENING_HOURS. Search results are ordered by building, room code and natural seat number.
- The room display refreshes the code every minute and at Beijing midnight. Scan links use /m1/checkin with the room and code in the URL fragment, not the HTTP query. A scan does not write attendance until the student confirms. A POST with the same code during the window is idempotent. Manual and scan submissions share the same failure counter and lock.
- Count breaches over (now − 30 days, now]. Enqueue M1_BREACH_WARNING on the third breach, at most once per rolling 30 days. M3 ACTIVE queues M1_ROOM_UNDER_REPAIR once per affected reservation and work order. M1-14-R2 uses the repair state at reservation start, using revisions accepted by then even when the scheduler is late. Keep NO_SHOW, record WAIVED_ROOM_UNDER_REPAIR in provenance and audit, skip the breach row and send a non-punitive M1_NO_SHOW notice. D-03 1.0.0 supports both added categories. No D schema changes.
