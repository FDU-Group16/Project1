"""M1-09/10/14 durable reminders, breach decisions and outbox retries.

Run `python -m services.m1.scheduler --once` or without --once for polling.
Tests inject `at`; HTTP callers cannot override the server clock.
"""
import argparse
import json
import math
import os
import signal
from threading import Event
from datetime import timedelta
from uuid import uuid4
from services.platform import utc_text
from services.m1 import core, dependencies, events, monitoring


BREACH_WINDOW = timedelta(days=30)


def enqueue_notification(conn, row, kind, at, *, waived=False):
    key = f"{row['id']}:{kind}"
    payload = events.notification(
        key, row['user_id'], row['id'], kind, row['room_name'], row['seat_number'], row['starts_at'],
        waived=waived,
    )
    core.enqueue(conn, key, 'notification', payload, at)


def repair_at_start(conn, row):
    # room_blocks only holds today's latest state. Reconstruct the last accepted
    # revision per work order at the start, then apply that revision's interval.
    # A RELEASED message uses the original startsAt and need not include endsAt.
    return conn.execute(
        """WITH latest AS (
               SELECT DISTINCT ON (source_id) action, detail
               FROM provenance
               WHERE room_id = %s AND source_system = 'M3' AND created_at <= %s
               ORDER BY source_id, (detail->>'revision')::bigint DESC
           )
           SELECT 1 FROM latest
           WHERE action = 'ACTIVE'
             AND (detail->>'startsAt')::timestamptz <= %s
             AND COALESCE((detail->>'endsAt')::timestamptz, 'infinity') > %s
           LIMIT 1""",
        (row['room_id'], row['starts_at'], row['starts_at'], row['starts_at']),
    ).fetchone() is not None


def record_breach(conn, row, deadline, at):
    # Both the threshold and the cooldown refer to the breach occurrence time,
    # not the later polling or delivery time. The caller holds the user lock.
    conn.execute(
        """INSERT INTO breaches(id,reservation_id,user_id,room_id,seat_id,reason,occurred_at)
           VALUES (%s,%s,%s,%s,%s,'NO_SHOW',%s) ON CONFLICT (reservation_id) DO NOTHING""",
        (str(uuid4()), row['id'], row['user_id'], row['room_id'], row['seat_id'], deadline),
    )
    window = conn.execute(
        """SELECT count(*) AS count, count(o.id) AS warnings
           FROM breaches b LEFT JOIN outbox o ON o.id = b.reservation_id || ':BREACH_WARNING'
           WHERE b.user_id = %s AND b.occurred_at > %s AND b.occurred_at <= %s""",
        (row['user_id'], deadline - BREACH_WINDOW, deadline),
    ).fetchone()
    if window['count'] == 3 and window['warnings'] == 0:
        enqueue_notification(conn, row, 'BREACH_WARNING', at)


def process_due(at=None):
    at = at or core.now()
    changed = 0
    with core.DB.connection() as conn:
        # Catch up in event order, including after downtime spanning multiple bookings.
        candidates = conn.execute(
            """SELECT id,room_id,user_id FROM reservations
               WHERE status='RESERVED' AND starts_at - interval '15 minutes' <= %s
               ORDER BY starts_at, id""", (at,),
        ).fetchall()
    for candidate in candidates:
        with core.DB.connection() as conn:
            core.lock(conn,'room:'+candidate['room_id'],'user:'+candidate['user_id'])
            row = conn.execute('SELECT * FROM reservations WHERE id=%s FOR UPDATE',(candidate['id'],)).fetchone()
            if row is None or row['status']!='RESERVED':
                continue
            for name,delta in [('BEFORE_START',-15),('CHECKIN_REMINDER',10)]:
                scheduled = row['starts_at']+timedelta(minutes=delta)
                before_start = name == 'BEFORE_START'
                if before_start and row['created_at'] > scheduled:
                    continue
                if scheduled <= at < row['starts_at'] + timedelta(minutes=(0 if before_start else 15)):
                    waived = not before_start and repair_at_start(conn, row)
                    enqueue_notification(conn, row, name, at, waived=waived)
            deadline = row['starts_at']+timedelta(minutes=15)
            if at>=deadline:
                conn.execute("UPDATE reservations SET status='NO_SHOW',cancelled_at=%s WHERE id=%s",(deadline,row['id']))
                detail = {'actorId': 'm1-scheduler', 'seatId': row['seat_id'], 'occurredAt': utc_text(deadline)}
                waived = repair_at_start(conn, row)
                if waived:
                    detail['reason'] = 'WAIVED_ROOM_UNDER_REPAIR'
                else:
                    record_breach(conn, row, deadline, at)
                enqueue_notification(conn, row, 'NO_SHOW', at, waived=waived)
                core.record(conn, 'M1', row['id'], row['room_id'], 'NO_SHOW', detail, at)
                changed += 1
    return changed


def reminder_window(row,kind):
    if kind=='BEFORE_START':
        return row['starts_at']-timedelta(minutes=15),row['starts_at']
    return row['starts_at']+timedelta(minutes=10),row['starts_at']+timedelta(minutes=15)


def flush_outbox(at=None, limit=100):
    fixed_clock=at
    results = {'accepted':0,'delivered':0,'simulated':0,'failed':0,'suppressed':0}
    current=fixed_clock or core.now()
    # Snapshot candidate IDs without claiming rows. A bounded list avoids busy
    # retries of another worker's first locked row and gives each candidate a turn.
    with core.DB.connection() as conn:
        candidates=conn.execute("SELECT id,kind,payload FROM outbox WHERE state='PENDING' AND next_attempt_at<=%s ORDER BY created_at,id LIMIT %s",(current,limit)).fetchall()
    for candidate in candidates:
        # Reminder delivery acquires room/user before its outbox row, matching
        # scheduling/cancellation transaction order.
        kind = events.notification_kind(candidate['payload'])
        reminder = candidate['kind'] == 'notification' and kind in {'BEFORE_START', 'CHECKIN_REMINDER'}
        with core.DB.connection() as conn:
            booking=None
            if reminder:
                booking=conn.execute('SELECT * FROM reservations WHERE id=%s',(candidate['payload'].get('sourceRef') or candidate['payload'].get('reservationId'),)).fetchone()
                if booking:
                    core.lock(conn,'room:'+booking['room_id'],'user:'+booking['user_id'])
                    booking=conn.execute('SELECT * FROM reservations WHERE id=%s FOR UPDATE',(booking['id'],)).fetchone()
            current=fixed_clock or core.now()
            row=conn.execute("SELECT * FROM outbox WHERE id=%s AND state='PENDING' AND next_attempt_at<=%s FOR UPDATE SKIP LOCKED",(candidate['id'],current)).fetchone()
            if row is None:
                continue
            if reminder:
                opening,closing=reminder_window(booking, kind) if booking else (None,None)
                if not booking or booking['status']!='RESERVED' or current>=closing:
                    conn.execute("UPDATE outbox SET state='SUPPRESSED',suppressed_at=%s,last_error='OBSOLETE_REMINDER' WHERE id=%s",(current,row['id']))
                    results['suppressed']+=1
                    continue
                if current<opening:
                    conn.execute('UPDATE outbox SET next_attempt_at=%s WHERE id=%s',(opening,row['id']))
                    continue
            # The row and, for reminders, reservation locks remain held through
            # this bounded HTTP request. Cancellation cannot race its preflight.
            try:
                state=dependencies.deliver(row['kind'],row['payload'])
            except Exception as exc:
                error=getattr(exc,'code',type(exc).__name__)
                attempts = row['attempts'] + 1
                if error == 'RECIPIENT_INVALID':
                    conn.execute(
                        """UPDATE outbox SET state='SUPPRESSED', attempts=%s, suppressed_at=%s,
                           last_error=%s WHERE id=%s""",
                        (attempts, current, error, row['id']),
                    )
                    results['suppressed'] += 1
                    continue
                retry_seconds = (1, 5, 30, 120, 600)[min(attempts - 1, 4)]
                conn.execute('UPDATE outbox SET attempts=%s,next_attempt_at=%s,last_error=%s WHERE id=%s',
                    (attempts,current+timedelta(seconds=retry_seconds),error,row['id']))
                results['failed']+=1
            else:
                conn.execute("UPDATE outbox SET state=%s,attempts=attempts+1,acknowledged_at=%s,delivered_at=%s,last_error=NULL WHERE id=%s",(state,current,current if state=='DELIVERED' else None,row['id']))
                results[state.lower()]+=1
    return results


def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--once',action='store_true')
    mode.add_argument('--healthcheck',action='store_true')
    parser.add_argument('--interval',type=float,default=30)
    parser.add_argument('--failure-limit',type=int,default=3)
    parser.add_argument('--batch-size',type=int,default=20)
    args=parser.parse_args()
    if not math.isfinite(args.interval) or not 0<args.interval<=3600:
        parser.error('--interval must be positive, finite and at most 3600 seconds')
    if not 1<=args.failure_limit<=100:
        parser.error('--failure-limit must be between 1 and 100')
    if not 1<=args.batch_size<=1000:
        parser.error('--batch-size must be between 1 and 1000')
    try:
        instance=monitoring.worker_id()
        dependency_mode=dependencies.dependency_mode()
        if args.healthcheck:
            healthy=monitoring.own_healthy(instance)
            print(json.dumps({'status':'healthy' if healthy else 'unhealthy'}),flush=True)
            return 0 if healthy else 1
        stale=int(os.getenv('M1_SCHEDULER_STALE_SECONDS',str(max(90,math.ceil(args.interval*3)))))
        if not args.interval<stale<=86400:
            raise ValueError('invalid stale threshold')
        core.migrate()
        run=monitoring.register(instance,stale)
    except Exception as exc:
        print(json.dumps({'status':'unhealthy','code':monitoring.error_code(exc)}),flush=True)
        return 1
    stop=Event()
    previous={sig:signal.signal(sig,lambda *_:stop.set()) for sig in (signal.SIGTERM,signal.SIGINT)}
    print(json.dumps({'workerId':instance,'dependencyMode':dependency_mode}),flush=True)
    failures=0
    exit_code=0
    try:
        while not stop.is_set():
            try:
                monitoring.update(instance,run,'RUNNING')
                result={'noShows':process_due(),'outbox':flush_outbox(limit=args.batch_size)}
                monitoring.update(instance,run,'OK')
                failures=0
                print(json.dumps(result),flush=True)
            except Exception as exc:
                failures+=1
                code=monitoring.error_code(exc)
                try:
                    monitoring.update(instance,run,'ERROR',code)
                except Exception:
                    pass  # DB outage expires the last successful heartbeat.
                print(json.dumps({'schedulerError':code,'consecutiveFailures':failures}),flush=True)
                if args.once or failures>=args.failure_limit or code=='SCHEDULER_INSTANCE_REPLACED':
                    exit_code=1
                    break
            if args.once:
                break
            stop.wait(args.interval)
    finally:
        try:
            monitoring.update(instance,run,'STOPPED')
        except Exception:
            pass
        for sig,handler in previous.items():
            signal.signal(sig,handler)
    return exit_code


if __name__=='__main__':
    raise SystemExit(main())
