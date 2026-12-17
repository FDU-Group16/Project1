"""M1 search against isolated PostgreSQL. Only D and the clock are controlled."""
from copy import deepcopy
from datetime import timedelta
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from services.m1 import core, dependencies
from services.m1.main import app
from services.m1.tests.provider_fixture import request_d
from services.m1.tests.test_behavior import BASE, ROOMS
from services.platform import utc_text


def slot(start, end):
    # BASE is 08:00 in Shanghai.
    return {'startsAt': utc_text(BASE + timedelta(hours=start - 8)),
            'endsAt': utc_text(BASE + timedelta(hours=end - 8))}


@unittest.skipUnless(os.getenv('TEST_M1_DATABASE_URL'), 'Requires disposable TEST_M1_DATABASE_URL')
class SearchCompletion(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            'M1_DATABASE_URL': os.environ['TEST_M1_DATABASE_URL'], 'APP_ENV': 'test',
            'M1_M2_TOKEN': 'fixture-m2', 'M1_M3_TOKEN': 'fixture-m3',
        }))
        self.client = self.enterContext(TestClient(app))
        with core.DB.connection() as conn:
            conn.execute('TRUNCATE breaches,outbox,provenance,room_blocks,reservation_checkin_attempts,reservations')
            conn.execute('UPDATE settings SET max_reservation_hours=4, booking_horizon_days=7, max_upcoming_reservations=3')
        self.now = BASE
        self.rooms = deepcopy(ROOMS)
        for room, code in zip(self.rooms, ['H3-101', 'H2-301', 'H4-201']):
            room.update(code=code, building=code[:2])
            room['seats'][0].update(number='A-10', socketType='FIXED')
            room['seats'][1].update(number='A-2', socketType='RAIL', hasSocket=True)
        self.enterContext(patch.object(core, 'now', lambda: self.now))
        self.enterContext(patch.object(dependencies, 'request_d', self.provider))

    def provider(self, path, token, payload=None):
        if path == '/internal/v1/rooms':
            return {'items': self.rooms}
        if path.startswith('/internal/v1/rooms/'):
            return next(room for room in self.rooms if path == '/internal/v1/rooms/' + room['id'])
        return request_d(path, token, payload)

    def search(self, start, end, user='dev-student-cs', expected=200, **filters):
        response = self.client.get('/api/v1/seats', params={**slot(start, end), **filters},
                                   headers={'Authorization': 'Bearer ' + user})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def book(self, start, end):
        response = self.client.post(
            '/api/v1/reservations', json={'roomId': 'public', 'seatId': 'public-s1', **slot(start, end)},
            headers={'Authorization': 'Bearer dev-student-cs', 'Idempotency-Key': 'search-test'},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def block(self, source, start, end=None):
        data = {'roomId': 'public', 'revision': 1, 'status': 'ACTIVE', 'startsAt': slot(start, start+1)['startsAt']}
        if end is not None:
            data['endsAt'] = slot(start, end)['endsAt']
        response = self.client.put(f'/internal/v1/room-blocks/{source}/search-test', json=data,
                                   headers={'Authorization': 'Bearer fixture-' + source})
        self.assertEqual(response.status_code, 200, response.text)

    def test_M1_02_AC1_other_student_never_gets_conflict_details_and_can_book_adjacent(self):
        self.book(10, 12)
        result = self.search(11, 13, user='dev-student-ee', roomId='public')
        self.assertFalse(result['userConflict'])
        self.assertNotIn('conflict', result)
        self.assertEqual([s['id'] for s in result['items']], ['public-s2'])
        self.assertEqual(len(self.search(12, 14, user='dev-student-ee', roomId='public')['items']), 2)

    def test_M1_02_AC2_building_room_socket_and_natural_order(self):
        result = self.search(10, 12)
        self.assertEqual([(s['roomCode'], s['number']) for s in result['items']], [
            ('H2-301', 'A-2'), ('H2-301', 'A-10'), ('H3-101', 'A-2'), ('H3-101', 'A-10'),
        ])
        filtered = self.search(10, 12, building='H2', roomId='cs', socket='FIXED')['items']
        self.assertEqual(len(filtered), 1)
        self.assertEqual([filtered[0][k] for k in ('building', 'roomId', 'socketType', 'openHour', 'closeHour')],
                         ['H2', 'cs', 'FIXED', 8, 22])
        self.assertEqual(self.search(10, 12, building='H2', roomId='public')['items'], [])
        self.assertEqual(self.search(10, 12, building='H4')['items'], [])

    def test_M1_02_AC3_open_ended_repair(self):
        self.block('m3', 11)
        self.assertEqual([s['roomId'] for s in self.search(12, 14)['items']], ['cs', 'cs'])

    def test_M1_02_AC4_room_reservation_half_open(self):
        self.block('m2', 14, 16)
        self.assertEqual(self.search(13, 15, roomId='public')['items'], [])
        self.assertEqual(len(self.search(16, 18, roomId='public')['items']), 2)

    def test_M1_02_AC5_only_authorized_selected_room_reveals_opening_hours(self):
        self.now = BASE + timedelta(hours=12, minutes=59)
        self.assertEqual(self.search(21, 23)['items'], [])
        closed = self.search(21, 23, roomId='public', expected=422)
        self.assertEqual(closed['code'], 'OUTSIDE_OPENING_HOURS')
        self.assertIn('08:00–22:00', closed['detail'])
        self.assertEqual(self.search(21, 23, roomId='ee'), self.search(21, 23, roomId='missing'))

    def test_M1_02_AC6_personal_overlap_across_rooms_only_returns_own_summary(self):
        booking = self.book(14, 16)
        result = self.search(15, 17, roomId='cs')
        summary = {k: booking[k] for k in ('id', 'roomName', 'seatNumber', 'startsAt', 'endsAt')}
        self.assertEqual(result, {'items': [], 'userConflict': True, 'conflict': summary})
        self.assertFalse(self.search(16, 18)['userConflict'])

    def test_M1_02_AC7_expired_unchecked_reservation_before_scheduler(self):
        self.book(14, 16)
        self.now = BASE + timedelta(hours=6, minutes=20)
        result = self.search(15, 16, roomId='public')
        self.assertFalse(result['userConflict'])
        self.assertIn('public-s1', {s['id'] for s in result['items']})
