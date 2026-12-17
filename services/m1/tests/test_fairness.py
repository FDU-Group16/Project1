"""M1-09, M1-10 and M1-14 against a disposable PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from services.m1 import core, dependencies, scheduler
from services.m1.main import app
from services.m1.tests.provider_fixture import request_d
from services.m1.tests.test_behavior import BASE, ROOMS
from services.platform import utc_text

STUDENT = 'dev-student-cs'
PEER = 'dev-student-ee'
START = BASE + timedelta(hours=2)
DEADLINE = START + timedelta(minutes=15)


@unittest.skipUnless(os.getenv('TEST_M1_DATABASE_URL'), 'Requires disposable TEST_M1_DATABASE_URL')
class FairnessTests(unittest.TestCase):
    def setUp(self):
        self.at = BASE
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict(os.environ, {
            'M1_DATABASE_URL': os.environ['TEST_M1_DATABASE_URL'], 'APP_ENV': 'test',
            'D_M1_TOKEN': 'fixture-d', 'M1_M3_TOKEN': 'fixture-m3', 'M1_M2_TOKEN': 'fixture-m2',
            'D_NOTIFICATION_TOKEN': 'fixture-d', 'D_AUDIT_TOKEN': 'fixture-d',
        }))
        self.enterContext(patch.object(core, 'now', lambda: self.at))
        self.enterContext(patch.object(dependencies, 'request_d', self.provider))
        core.migrate()
        with core.DB.connection() as conn:
            conn.execute('TRUNCATE breaches,outbox,provenance,room_blocks,reservation_checkin_attempts,reservations')
            conn.execute('UPDATE settings SET max_reservation_hours=4, booking_horizon_days=7, max_upcoming_reservations=3')

    @staticmethod
    def provider(path, token, payload=None):
        for room in ROOMS:
            if path == '/internal/v1/rooms/' + room['id']:
                return room
        return request_d(path, token, payload)

    @staticmethod
    def headers(user):
        return {'Authorization': 'Bearer ' + user}

    def get(self, path, user=STUDENT):
        response = self.client.get('/api/v1/' + path, headers=self.headers(user))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def book(self, start=START, *, user=STUDENT, room='public', seat='s1'):
        response = self.client.post('/api/v1/reservations', json={
            'roomId': room, 'seatId': f'{room}-{seat}', 'startsAt': utc_text(start),
            'endsAt': utc_text(start + timedelta(hours=1)),
        }, headers={**self.headers(user), 'Idempotency-Key': str(uuid4())})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['id']

    def repair(self, order, revision=1, status='ACTIVE', *, start=BASE, end=None, expected=200):
        block = {'roomId': 'public', 'revision': revision, 'status': status, 'startsAt': utc_text(start)}
        if end is not None:
            block['endsAt'] = utc_text(end)
        response = self.client.put(
            '/internal/v1/room-blocks/m3/' + order, headers=self.headers('fixture-m3'), json=block,
        )
        self.assertEqual(response.status_code, expected, response.text)

    def notices(self, category):
        with core.DB.connection() as conn:
            records = conn.execute(
                """SELECT payload FROM outbox WHERE kind='notification' AND payload->>'category'=%s
                   ORDER BY created_at, id""", (category,),
            )
            return [record['payload'] for record in records]

    def test_M1_14_R1_only_affected_future_bookings_once_per_order(self):
        first = self.book()
        second = self.book(user=PEER, seat='s2')
        self.book(START + timedelta(hours=1))  # Touches the end of the block.
        self.book(START + timedelta(hours=2), room='cs')
        cancelled = self.book(START - timedelta(hours=1), user=PEER)
        self.assertEqual(self.client.post(f'/api/v1/reservations/{cancelled}/cancel',
                                         headers=self.headers(PEER)).status_code, 200)
        end = START + timedelta(hours=1)
        order = 'x' * 128
        self.repair(order, end=end)
        self.repair(order, end=end)
        self.repair(order, revision=2, end=end)
        self.repair(order, revision=1, end=end, expected=409)
        self.repair('second', end=end)
        notices = self.notices('M1_ROOM_UNDER_REPAIR')
        self.assertCountEqual([(n['sourceRef'], n['recipientId']) for n in notices],
                              [(first, STUDENT), (second, PEER)] * 2)
        self.assertEqual(len({n['eventId'] for n in notices}), 4)
        for notice in notices:
            self.assertLessEqual(len(notice['eventId']), 128)
            self.assertIn('您可免责取消', notice['body'])
        self.assertEqual(scheduler.flush_outbox()['failed'], 0)
        self.assertEqual(self.get('reservations/' + first)['status'], 'RESERVED')

    def test_M1_14_AC1_multiple_orders_released_before_polling_preserve_waiver(self):
        booking = self.book()
        self.repair('early')
        self.repair('covering', start=START)
        self.at = START - timedelta(seconds=1)
        self.repair('early', 2, 'RELEASED')
        self.at = START + timedelta(seconds=1)
        self.repair('covering', 2, 'RELEASED', start=START)
        self.at = START + timedelta(minutes=10)
        scheduler.process_due()
        reminder, = self.notices('M1_REMINDER_CHECKIN')
        self.assertIn('不计违约', reminder['body'])
        self.at = DEADLINE + timedelta(days=1)
        self.assertEqual(scheduler.process_due(), 1)
        self.assertEqual(scheduler.process_due(), 0)
        detail = self.get('reservations/' + booking)
        self.assertEqual(detail['status'], 'NO_SHOW')
        self.assertEqual(detail.get('waiverReason'), 'WAIVED_ROOM_UNDER_REPAIR')
        self.assertEqual(self.get('breaches/summary'), {'last30Days': 0, 'total': 0})
        self.assertEqual(self.get('breaches')['items'], [])
        notice, = self.notices('M1_NO_SHOW')
        self.assertIn('不计违约', notice['title'])
        self.assertIn('不计违约', notice['body'])
        entries = self.get('rooms/public/provenance', 'dev-operator')['items']
        event, = [item for item in entries if item['action'] == 'NO_SHOW']
        self.assertEqual(event['detail']['reason'], 'WAIVED_ROOM_UNDER_REPAIR')
        self.assertEqual(event['detail']['occurredAt'], utc_text(DEADLINE))
        with core.DB.connection() as conn:
            audit, = conn.execute(
                """SELECT payload FROM outbox WHERE kind='audit'
                   AND payload->>'action'='m1.reservation.no_show'"""
            ).fetchall()
            self.assertEqual(audit['payload']['detail']['reason'], 'WAIVED_ROOM_UNDER_REPAIR')

    def test_M1_14_AC1_half_open_ended_released_and_late_orders_do_not_waive(self):
        self.book()
        self.repair('finished', end=START)
        self.repair('tombstone', 2, 'RELEASED')
        self.repair('tombstone', expected=409)
        self.repair('released')
        self.at = START
        self.repair('released', 2, 'RELEASED')
        self.at += timedelta(seconds=1)
        self.repair('later', start=self.at)
        self.assertEqual(len(self.notices('M1_ROOM_UNDER_REPAIR')), 1)
        self.at = DEADLINE
        self.assertEqual(self.get('breaches/summary'), {'last30Days': 1, 'total': 1})
        self.assertEqual(self.notices('M1_NO_SHOW')[0]['title'], '预约已取消并记违约')

    def test_M1_10_AC1_M1_10_AC2_personal_snapshot_summary_and_window_boundary(self):
        booking = self.book()
        self.book(user=PEER, seat='s2')
        self.book(START + timedelta(hours=1))
        path = '/api/v1/breaches/summary'
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.headers('dev-operator')).status_code, 403)
        self.at = DEADLINE
        self.assertEqual(self.get('breaches/summary'), {'last30Days': 1, 'total': 1})
        self.at += timedelta(days=30)
        summary = self.get('breaches/summary')
        self.assertEqual(summary, {'last30Days': 1, 'total': 2})
        self.assertEqual(self.get('breaches/summary', PEER), {'last30Days': 0, 'total': 1})
        page = self.get('breaches?offset=1&limit=1')
        self.assertEqual(page['total'], summary['total'])
        item, = page['items']
        self.assertEqual(item['reservationId'], booking)
        self.assertEqual((item['roomName'], item['seatNumber']), ('public', '01'))
        self.assertEqual(item['occurredAt'], utc_text(DEADLINE))
        self.assertNotIn('userId', item)
        self.assertEqual(self.notices('M1_BREACH_WARNING'), [])

    def test_M1_10_AC3_M1_09_AC5_concurrent_catchup_warns_on_third_only(self):
        third = self.book(START + timedelta(hours=2))
        self.book(START + timedelta(hours=1))
        self.book()
        self.at = DEADLINE + timedelta(days=31)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(scheduler.process_due, [self.at, self.at])), 3)
        self.assertEqual(self.get('breaches/summary'), {'last30Days': 0, 'total': 3})
        warnings = self.notices('M1_BREACH_WARNING')
        self.assertEqual(len(warnings), 1)
        warning = warnings[0]
        self.assertEqual((warning['sourceRef'], warning['recipientId']), (third, STUDENT))
        self.assertEqual(scheduler.flush_outbox()['failed'], 0)

    def test_M1_10_AC3_no_fourth_warning_or_repeat_during_rolling_cooldown(self):
        bookings = {}
        # Day 30 reaches a count of three again after day 0 drops out, but the
        # warning from day 20 is still in the window. Day 50 may warn again.
        for day in (0, 10, 20, 30, 40, 50, 51):
            self.at = BASE + timedelta(days=day)
            bookings[day] = self.book(START + timedelta(days=day))
            self.at = DEADLINE + timedelta(days=day)
            self.assertEqual(scheduler.process_due(), 1)
        self.assertEqual(self.get('breaches/summary'), {'last30Days': 4, 'total': 7})
        warnings = self.notices('M1_BREACH_WARNING')
        self.assertEqual([n['sourceRef'] for n in warnings], [bookings[20], bookings[50]])
