"""Behavioral M1 tests against a disposable real PostgreSQL database.

Set TEST_M1_DATABASE_URL explicitly. External D responses are isolated fixtures;
root network integration tests additionally verify the actual D02 HTTP adapter.
"""
import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from services.m1 import core,dependencies,scheduler,checkin
from services.m1.main import app
from services.m1.tests.provider_fixture import request_d
from services.platform import Problem,utc_text

BASE=datetime(2026,10,22,0,tzinfo=timezone.utc)
ROOMS=[{'id':rid,'name':rid,'departmentId':dept,'openHour':8,'closeHour':22,
        'weekdays':list(range(7)),'active':True,'retired':False,
        'seats':[{'id':rid+'-s1','roomId':rid,'number':'01','hasSocket':True,'active':True,'retired':False},
                 {'id':rid+'-s2','roomId':rid,'number':'02','hasSocket':False,'active':True,'retired':False}]}
       for rid,dept in [('public',None),('cs','cs'),('ee','ee')]]


@unittest.skipUnless(os.getenv('TEST_M1_DATABASE_URL'),'Requires explicit disposable TEST_M1_DATABASE_URL')
class M1Behavior(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env=patch.dict(os.environ,{'M1_DATABASE_URL':os.environ['TEST_M1_DATABASE_URL'],
            'APP_ENV':'test','D_NOTIFICATION_TOKEN':'test','D_AUDIT_TOKEN':'test','M1_CHECKIN_SECRET':'test-only-secret-value-with-more-than-32-characters',
            'M1_M2_TOKEN':'test-m2','M1_M3_TOKEN':'test-m3'})
        cls.env.start()
        core.migrate()
        cls.client=TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.env.stop()

    def setUp(self):
        with core.DB.connection() as conn:
            conn.execute('TRUNCATE breaches,outbox,provenance,room_blocks,reservation_checkin_attempts,reservations')
            conn.execute('UPDATE settings SET max_reservation_hours=4, booking_horizon_days=7, max_upcoming_reservations=3')
        self.rooms=copy.deepcopy(ROOMS)
        self.clock=BASE
        self.patches=[patch.object(core,'now',lambda:self.clock),
            patch.object(dependencies,'rooms',lambda:self.rooms),
            patch.object(dependencies,'room',self.get_room),
            patch.object(dependencies,'request_d',request_d)]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def get_room(self,room_id):
        for room in self.rooms:
            if room['id']==room_id:
                return room
        raise Problem(404,'ROOM_NOT_FOUND','Room not found.')

    def headers(self,user='dev-student-cs',key=None):
        result={'Authorization':'Bearer '+user}
        if key:
            result['Idempotency-Key']=key
        return result

    def payload(self,room='public',seat='s1',start=2,end=3):
        return {'roomId':room,'seatId':room+'-'+seat,'startsAt':utc_text(BASE+timedelta(hours=start)),
                'endsAt':utc_text(BASE+timedelta(hours=end))}

    def book(self,key='one',user='dev-student-cs',**kwargs):
        return self.client.post('/api/v1/reservations',json=self.payload(**kwargs),headers=self.headers(user,key))

    def search(self,**params):
        args={'startsAt':self.payload()['startsAt'],'endsAt':self.payload()['endsAt'],**params}
        return self.client.get('/api/v1/seats',params=args,headers=self.headers())

    def block(self,source='m3',key='repair',revision=1,status='ACTIVE',**kwargs):
        payload={'roomId':'public','revision':revision,'status':status,'startsAt':self.payload()['startsAt'],**kwargs}
        return self.client.put(f'/internal/v1/room-blocks/{source}/{key}',json=payload,
                              headers={'Authorization':'Bearer test-'+source})

    def test_m101_department_filter_and_direct_booking_denial(self):
        # M1-01-AC1 / M1-01-AC2: public and own department only, even on direct booking.
        result=self.search()
        self.assertEqual(result.status_code,200)
        self.assertEqual({i['roomId'] for i in result.json()['items']},{'public','cs'})
        self.assertEqual(self.book(room='ee').status_code,403)
        self.assertEqual(self.client.get('/api/v1/seats',params=self.payload()).status_code,401)

    def test_m102_socket_inactive_and_closed_room_filters(self):
        self.assertTrue(all(i['hasSocket'] for i in self.search(hasSocket='true').json()['items']))
        self.rooms[0]['seats'][0]['active']=False
        self.rooms[1]['active']=False
        self.assertEqual([i['id'] for i in self.search().json()['items']],['public-s2'])
        self.assertEqual(self.search(startsAt=utc_text(BASE+timedelta(hours=15)),endsAt=utc_text(BASE+timedelta(hours=16))).json()['items'],[])

    def test_M1_02_AC2_socket_contract_and_legacy_filter(self):
        self.rooms[0]['seats'][0]['socketType'] = 'FIXED'
        self.rooms[0]['seats'][1].update(socketType='RAIL', hasSocket=True)
        self.rooms[1]['seats'][0]['socketType'] = 'FIXED'
        self.rooms[1]['seats'][1]['socketType'] = 'NONE'
        visible = lambda **filters: {item['id'] for item in self.search(**filters).json()['items']}
        self.assertEqual(visible(socket='RAIL'), {'public-s2'})
        self.assertEqual(visible(socket='FIXED'), {'public-s1', 'cs-s1'})
        self.assertEqual(visible(socket='ANY_SOCKET'), visible(hasSocket='true'))
        self.assertEqual(visible(socket='ANY'), {'public-s1', 'public-s2', 'cs-s1', 'cs-s2'})

    def test_M1_03_AC5_upcoming_quota_and_cancel(self):
        bookings = [self.book(key=str(hour), start=hour, end=hour + 1) for hour in (2, 3, 4)]
        for booking in bookings:
            self.assertEqual(booking.status_code, 200, booking.text)
        self.assertEqual(self.book(key='4', start=4, end=5).json()['id'], bookings[2].json()['id'])
        rejected = self.book(key='fourth', start=5, end=6)
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(rejected.json()['code'], 'RESERVATION_QUOTA_EXCEEDED')
        reservation_id = bookings[0].json()['id']
        self.assertEqual(self.client.post(f'/api/v1/reservations/{reservation_id}/cancel', headers=self.headers()).status_code, 200)
        self.assertEqual(self.book(key='fourth', start=5, end=6).status_code, 200)

    def test_M1_12_settings_permissions_limits_and_horizon(self):
        path = '/api/v1/settings'
        settings = {'maxReservationHours': 8, 'bookingHorizonDays': 1, 'maxUpcomingReservations': 1}
        self.assertEqual(self.client.put(path, json=settings, headers=self.headers('dev-room-admin')).status_code, 403)
        admin = self.headers('dev-config-admin')
        for key, value in [('maxReservationHours', 9), ('bookingHorizonDays', 0), ('maxUpcomingReservations', 11)]:
            result = self.client.put(path, json={key: value}, headers=admin)
            self.assertEqual(result.status_code, 422)
            self.assertEqual(result.json()['code'], 'SETTING_OUT_OF_RANGE')
        self.assertEqual(self.client.put(path, json=settings, headers=admin).json(), settings)
        self.assertEqual(self.client.get(path, headers=self.headers()).json(), settings)
        self.assertEqual(self.book(key='too-far', start=26, end=27).status_code, 422)
        self.assertEqual(self.book().status_code, 200)
        self.assertEqual(self.book(key='second', start=3, end=4).json()['code'], 'RESERVATION_QUOTA_EXCEEDED')

    def test_M1_08_AC4_checkin_lock_and_expiry(self):
        booking = self.book().json()
        path = f"/api/v1/reservations/{booking['id']}/check-in"
        self.clock = BASE + timedelta(hours=2)
        for _ in range(5):
            wrong = self.client.post(path, json={'code': 'WRONG'}, headers=self.headers())
            self.assertEqual(wrong.status_code, 422, wrong.text)
        code = checkin.daily_code('public', self.clock)
        next_attempt = self.client.post(path, json={'code': code}, headers=self.headers())
        self.assertEqual(next_attempt.status_code, 429, next_attempt.text)
        self.assertEqual(next_attempt.json()['code'], 'CHECKIN_LOCKED')
        self.clock += timedelta(minutes=10)
        result = self.client.post(path, json={'code': code}, headers=self.headers())
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['status'], 'CHECKED_IN')

    def test_M1_07_AC1_AC2_AC3_midnight_permissions_and_privacy(self):
        # M1-07-AC3: neither audit nor provenance contains the room code.
        path = '/api/v1/rooms/public/check-in-code'
        self.assertEqual(self.client.get(path, headers=self.headers()).status_code, 403)
        headers = self.headers('dev-room-admin')
        self.clock = BASE + timedelta(hours=15, minutes=59)
        result = self.client.get(path, headers=headers)
        self.assertEqual(result.headers['Cache-Control'], 'no-store')
        self.assertEqual(result.json()['roomName'], 'public')
        code = result.json()['code']
        self.assertEqual(self.client.get(path, headers=headers).json()['code'], code)
        self.clock += timedelta(minutes=1)
        self.assertEqual(result.json()['expiresAt'], utc_text(self.clock))
        tomorrow = self.client.get(path, headers=headers).json()['code']
        self.assertNotEqual(code, tomorrow)
        with core.DB.connection() as conn:
            records = conn.execute('SELECT * FROM provenance').fetchall()
            events = conn.execute('SELECT payload FROM outbox').fetchall()
        self.assertEqual(len(records), 3)
        self.assertEqual(len(events), 3)
        for value in (code, tomorrow):
            self.assertNotIn(value, str(records) + str(events))

    def test_M1_08_AC2_AC6_scan_owner_room_window_and_concurrency(self):
        booking = self.book().json()
        body = {'roomId': 'public', 'code': checkin.daily_code('public', BASE)}

        def scan(user='dev-student-cs', **changes):
            return self.client.post('/api/v1/check-in', json={**body, **changes}, headers=self.headers(user))

        start = BASE + timedelta(hours=2)
        self.clock = start - timedelta(minutes=15, seconds=1)
        lookup = '/api/v1/check-in?roomId=public'
        self.assertEqual(self.client.get(lookup, headers=self.headers()).status_code, 404)
        self.assertEqual(scan().json()['code'], 'NO_RESERVATION_TO_CHECK_IN')
        self.clock += timedelta(seconds=1)
        self.assertEqual(scan('dev-room-admin').status_code, 403)
        self.assertEqual(scan('dev-student-ee').status_code, 404)
        self.assertEqual(scan(roomId='cs').status_code, 404)
        self.assertEqual(scan(reservationId=booking['id']).status_code, 422)
        self.assertEqual(self.client.get(lookup, headers=self.headers('dev-student-ee')).status_code, 404)
        preview = self.client.get(lookup, headers=self.headers()).json()
        self.assertEqual((preview['id'], preview['status']), (booking['id'], 'RESERVED'))
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: scan(), range(2)))
        for reply in replies:
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertEqual(reply.json()['id'], booking['id'])
            self.assertEqual(reply.json()['status'], 'CHECKED_IN')
            self.assertEqual(reply.json()['checkedInAt'], utc_text(self.clock))
        self.clock = start + timedelta(minutes=14, seconds=59)
        self.assertEqual(scan().json()['checkedInAt'], replies[0].json()['checkedInAt'])
        self.clock += timedelta(seconds=1)
        self.assertEqual(self.client.get(lookup, headers=self.headers()).status_code, 404)
        self.assertEqual(scan().status_code, 404)
        with core.DB.connection() as conn:
            changes = conn.execute("SELECT * FROM provenance WHERE action='CHECKED_IN'").fetchall()
        self.assertEqual(len(changes), 1)

    def test_M1_08_AC3_AC4_scan_and_typed_attempts_share_lock(self):
        booking = self.book().json()
        self.clock = BASE + timedelta(hours=2)
        path = f"/api/v1/reservations/{booking['id']}/check-in"
        other = checkin.daily_code('cs', self.clock)
        for _ in range(4):
            result = self.client.post(path, json={'code': other}, headers=self.headers())
            self.assertEqual(result.status_code, 422)
        body = {'roomId': 'public', 'code': other}
        self.assertEqual(self.client.post('/api/v1/check-in', json=body, headers=self.headers()).status_code, 422)
        code = checkin.daily_code('public', self.clock)
        body['code'] = code
        self.assertEqual(self.client.post('/api/v1/check-in', json=body, headers=self.headers()).status_code, 429)
        self.assertEqual(self.client.post(path, json={'code': code}, headers=self.headers()).status_code, 429)
        self.clock += timedelta(minutes=10)
        formatted = (code[:5] + ' - ' + code[5:]).lower()
        self.assertEqual(self.client.post(path, json={'code': formatted}, headers=self.headers()).status_code, 200)

    def test_m103_duration_whole_hour_window_and_utc_validation(self):
        for start,end in [(2,7),(2,2),(2,2.5),(-1,1),(167,169)]:
            self.assertEqual(self.book(start=start,end=end).status_code,422)
        body=self.payload();body['startsAt']='2026-10-22T10:00:00+08:00'
        self.assertEqual(self.client.post('/api/v1/reservations',json=body,headers=self.headers(key='x')).status_code,422)
        body['startsAt']='20261022T020000Z'
        self.assertEqual(self.client.post('/api/v1/reservations',json=body,headers=self.headers(key='x')).status_code,422)

    def test_m103_settings_and_idempotency(self):
        self.assertEqual(self.client.put('/api/v1/settings',json={'maxReservationHours':6},headers=self.headers()).status_code,403)
        self.assertEqual(self.client.put('/api/v1/settings',json={'maxReservationHours':6},headers=self.headers('dev-config-admin')).status_code,200)
        first=self.book(end=7)
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(self.book(end=7).json()['id'],first.json()['id'])
        self.assertEqual(self.book(end=6).status_code,409)
        self.assertEqual(self.client.post('/api/v1/reservations',json=self.payload(),headers=self.headers()).status_code,422)

    def test_m103_concurrent_seat_and_user_conflicts(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(lambda user:self.book(key=user,user=user),['dev-student-cs','dev-student-ee']))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])
        winner=next(r.json()['userId'] for r in results if r.status_code==200)
        self.assertEqual(self.book(key='other-seat',user=winner,seat='s2').status_code,409)

    def test_m103_half_open_boundary_and_cancel(self):
        # M1-04-AC4: the repeated cancellation is idempotent.
        first=self.book().json()
        self.assertEqual(self.book(key='adjacent',start=3,end=4).status_code,200)
        path='/api/v1/reservations/'+first['id']+'/cancel'
        self.assertEqual(self.client.post(path,headers=self.headers('dev-student-ee')).status_code,404)
        self.assertEqual(self.client.post(path,headers=self.headers()).status_code,200)
        self.assertEqual(self.client.post(path,headers=self.headers()).status_code,200)
        self.assertEqual(self.book(key='replacement').status_code,200)
        self.clock=BASE+timedelta(hours=2)
        replacement=self.client.get('/api/v1/reservations',headers=self.headers()).json()['items']
        current=next(r for r in replacement if r['startsAt']==self.payload()['startsAt'])
        self.assertEqual(self.client.post('/api/v1/reservations/'+current['id']+'/cancel',headers=self.headers()).status_code,409)

    def test_M1_08_AC1_AC2_AC3_owner_room_day_and_time_window(self):
        reservation=self.book().json()
        path='/api/v1/reservations/'+reservation['id']+'/check-in'
        code=checkin.daily_code('public',BASE)
        denied = self.client.post(path, json={'code': code}, headers=self.headers())
        self.assertEqual((denied.status_code, denied.json()['code']), (409, 'CHECKIN_NOT_OPEN'))
        self.clock=BASE+timedelta(hours=2)
        self.assertEqual(self.client.post(path,json={'code':code},headers=self.headers('dev-student-ee')).status_code,404)
        for wrong in ['错误编码',checkin.daily_code('cs',self.clock),checkin.daily_code('public',self.clock-timedelta(days=1))]:
            self.assertEqual(self.client.post(path,json={'code':wrong},headers=self.headers()).status_code,422)
        response=self.client.post(path,json={'code':code},headers=self.headers())
        self.assertEqual(response.json()['status'],'CHECKED_IN')
        self.assertEqual(self.client.post(path,json={'code':code},headers=self.headers()).status_code,200)
        self.clock+=timedelta(minutes=15)
        denied = self.client.post(path, json={'code': code}, headers=self.headers())
        self.assertEqual((denied.status_code, denied.json()['code']), (409, 'CHECKIN_CLOSED'))

    def test_M1_08_AC2_AC5_early_checkin_and_pending_reminder(self):
        booking = self.book(start=3, end=5).json()
        path = f"/api/v1/reservations/{booking['id']}/check-in"
        body = {'code': checkin.daily_code('public', BASE)}
        start = BASE + timedelta(hours=3)
        self.clock = start - timedelta(minutes=15, seconds=1)
        denied = self.client.post(path, json=body, headers=self.headers())
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(denied.json()['code'], 'CHECKIN_NOT_OPEN')
        self.assertEqual(denied.json()['detail'], '签到时间为 10:45–11:15')

        self.clock += timedelta(seconds=1)
        scheduler.process_due()
        result = self.client.post(path, json=body, headers=self.headers())
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['checkedInAt'], utc_text(self.clock))
        self.assertEqual(result.json()['startsAt'], booking['startsAt'])
        # M1-08-AC5: suppress the queued reminder and skip the later reminder and no-show.
        self.assertEqual(scheduler.flush_outbox()['suppressed'], 1)
        self.clock = start + timedelta(minutes=10)
        scheduler.process_due()
        self.clock = start + timedelta(minutes=15)
        self.assertEqual(scheduler.process_due(), 0)
        with core.DB.connection() as conn:
            notices = conn.execute("SELECT state FROM outbox WHERE kind='notification'").fetchall()
        self.assertEqual([notice['state'] for notice in notices], ['SUPPRESSED'])

    def test_m104_deadline_rechecked_after_lock_wait(self):
        reservation=self.book().json()
        self.clock=BASE+timedelta(hours=2,minutes=14,seconds=59)
        original_lock=core.lock
        def delayed_lock(conn,*keys):
            original_lock(conn,*keys)
            self.clock+=timedelta(seconds=2)
        with patch.object(core,'lock',delayed_lock):
            result=self.client.post('/api/v1/reservations/'+reservation['id']+'/check-in',json={'code':checkin.daily_code('public',self.clock)},headers=self.headers())
        self.assertEqual(result.status_code,409)

    def test_m102_user_overlap_hides_unbookable_seats(self):
        self.book()
        self.assertEqual(self.search().json()['items'],[])

    def test_m104_code_permission_and_missing_secret(self):
        self.assertEqual(self.client.get('/api/v1/rooms/public/check-in-code',headers=self.headers()).status_code,403)
        self.assertEqual(self.client.get('/api/v1/rooms/public/check-in-code',headers=self.headers('dev-room-admin')).status_code,200)
        with patch.dict(os.environ,{'M1_CHECKIN_SECRET':''}):
            self.assertEqual(self.client.get('/api/v1/rooms/public/check-in-code',headers=self.headers('dev-room-admin')).status_code,503)

    def test_m105_exact_deadlines_restart_and_breach_idempotency(self):
        # M1-09-AC1 / M1-09-AC2: repeating every poll must not duplicate events.
        reservation=self.book().json()
        for minutes,expected in [(104,0),(105,1),(129,1),(130,2),(134,2),(135,3)]:
            self.clock=BASE+timedelta(minutes=minutes)
            scheduler.process_due();scheduler.process_due()
            with core.DB.connection() as conn:
                events=conn.execute("SELECT count(*) AS n FROM outbox WHERE kind='notification'").fetchone()['n']
            self.assertEqual(events,expected)
        with core.DB.connection() as conn:
            self.assertEqual(conn.execute('SELECT count(*) AS n FROM breaches').fetchone()['n'],1)
        response=self.client.get('/api/v1/reservations/'+reservation['id'],headers=self.headers())
        self.assertEqual(response.json()['status'],'NO_SHOW')
        self.assertEqual(self.book(key='released',user='dev-student-ee',start=3,end=4).status_code,200)

    def test_m105_downtime_skips_obsolete_reminders(self):
        # M1-09-AC3: late recovery emits just the final notification.
        self.book()
        self.clock=BASE+timedelta(hours=4)
        self.assertEqual(scheduler.process_due(),1)
        with core.DB.connection() as conn:
            events=conn.execute("SELECT payload FROM outbox WHERE kind='notification'").fetchall()
        self.assertEqual([r['payload']['category'] for r in events],['M1_NO_SHOW'])

    def test_m105_expired_reservation_does_not_block_without_scheduler(self):
        self.book(end=5)
        self.clock=BASE+timedelta(hours=2,minutes=15)
        self.assertEqual(self.book(key='new',user='dev-student-ee',start=3,end=4).status_code,200)
        self.assertIn('public-s1',[item['id'] for item in self.search(startsAt=utc_text(BASE+timedelta(hours=4)),endsAt=utc_text(BASE+timedelta(hours=5))).json()['items']])

    def test_m105_outbox_retry_and_acknowledged_not_delivered(self):
        self.book()
        with patch.object(dependencies,'request_d',side_effect=Problem(503,'DEPENDENCY_UNAVAILABLE','Unavailable')):
            self.assertGreater(scheduler.flush_outbox()['failed'],0)
        with core.DB.connection() as conn:
            self.assertTrue(all(r['state']=='PENDING' for r in conn.execute('SELECT state FROM outbox').fetchall()))
        self.clock+=timedelta(seconds=10)
        self.assertGreater(scheduler.flush_outbox()['accepted'],0)
        with core.DB.connection() as conn:
            self.assertTrue(all(r['state']=='ACCEPTED' for r in conn.execute('SELECT state FROM outbox').fetchall()))

    def test_m105_failed_reminder_is_suppressed_after_cancellation(self):
        reservation=self.book().json()
        self.clock=BASE+timedelta(hours=1,minutes=45)
        scheduler.process_due()
        with patch.object(dependencies,'request_d',side_effect=Problem(503,'DEPENDENCY_UNAVAILABLE','Unavailable')):
            scheduler.flush_outbox()
        self.client.post('/api/v1/reservations/'+reservation['id']+'/cancel',headers=self.headers())
        self.clock+=timedelta(seconds=10)
        result=scheduler.flush_outbox()
        self.assertEqual(result['suppressed'],1)
        with core.DB.connection() as conn:
            notification=conn.execute("SELECT * FROM outbox WHERE kind='notification'").fetchone()
            audits=conn.execute("SELECT state FROM outbox WHERE kind='audit'").fetchall()
        self.assertEqual(notification['state'],'SUPPRESSED')
        self.assertIsNotNone(notification['suppressed_at'])
        self.assertIsNone(notification['delivered_at'])
        self.assertTrue(all(row['state']=='ACCEPTED' for row in audits))

    def test_m105_failed_reminders_expire_but_no_show_still_delivers(self):
        self.book()
        self.clock=BASE+timedelta(hours=1,minutes=45)
        scheduler.process_due()
        with patch.object(dependencies,'request_d',side_effect=Problem(503,'DEPENDENCY_UNAVAILABLE','Unavailable')):
            scheduler.flush_outbox()
        self.clock=BASE+timedelta(hours=2,minutes=10)
        scheduler.process_due()
        with patch.object(dependencies,'request_d',side_effect=Problem(503,'DEPENDENCY_UNAVAILABLE','Unavailable')):
            self.assertEqual(scheduler.flush_outbox()['suppressed'],1)
        self.clock=BASE+timedelta(hours=2,minutes=15)
        scheduler.process_due()
        self.assertEqual(scheduler.flush_outbox()['suppressed'],1)
        with core.DB.connection() as conn:
            events=conn.execute("SELECT payload,state FROM outbox WHERE kind='notification'").fetchall()
        self.assertEqual({row['payload']['category']:row['state'] for row in events},
            {'M1_REMINDER_BEFORE_START':'SUPPRESSED','M1_REMINDER_CHECKIN':'SUPPRESSED','M1_NO_SHOW':'ACCEPTED'})

    def test_m105_failed_reminder_suppressed_after_checkin(self):
        reservation=self.book().json()
        self.clock=BASE+timedelta(hours=2,minutes=10)
        scheduler.process_due()
        with patch.object(dependencies,'request_d',side_effect=Problem(503,'DEPENDENCY_UNAVAILABLE','Unavailable')):
            scheduler.flush_outbox()
        result=self.client.post('/api/v1/reservations/'+reservation['id']+'/check-in',
            json={'code':checkin.daily_code('public',self.clock)},headers=self.headers())
        self.assertEqual(result.status_code,200)
        self.clock+=timedelta(seconds=10)
        self.assertEqual(scheduler.flush_outbox()['suppressed'],1)
        with core.DB.connection() as conn:
            self.assertEqual(conn.execute("SELECT state FROM outbox WHERE kind='notification'").fetchone()['state'],'SUPPRESSED')

    def test_m106_history_is_private_and_rebook_checks_current_rules(self):
        # M1-05-AC1 and M1-06: a cancelled seat remains private, and rebooking checks the current room state.
        reservation=self.book().json()
        self.client.post('/api/v1/reservations/'+reservation['id']+'/cancel',headers=self.headers())
        self.assertEqual(self.client.get('/api/v1/reservations?scope=history',headers=self.headers()).json()['total'],1)
        self.assertEqual(self.client.get('/api/v1/reservations?scope=history',headers=self.headers('dev-student-ee')).json()['total'],0)
        self.rooms[0]['active']=False
        result=self.client.post('/api/v1/reservations/'+reservation['id']+'/rebook',json={'startsAt':self.payload()['startsAt'],'endsAt':self.payload()['endsAt']},headers=self.headers(key='rebook'))
        self.assertEqual(result.status_code,409)

    def test_M1_06_AC1_M1_05_AC2_rebook_preserves_original_and_current(self):
        original = self.book().json()
        endpoint = '/api/v1/reservations/' + original['id']
        self.assertEqual(self.client.post(endpoint + '/cancel', headers=self.headers()).status_code, 200)
        new_slot = self.payload(start=4, end=5)
        created = self.client.post(endpoint + '/rebook', headers=self.headers(key='next'),
                                   json={key: new_slot[key] for key in ('startsAt', 'endsAt')})
        self.assertEqual(created.status_code, 200, created.text)
        current = self.client.get('/api/v1/reservations?scope=current', headers=self.headers()).json()
        history = self.client.get('/api/v1/reservations?scope=history', headers=self.headers()).json()
        self.assertEqual((current['total'], history['total']), (1, 1))
        self.assertEqual(current['items'][0]['id'], created.json()['id'])
        self.assertEqual(current['items'][0]['seatId'], original['seatId'])
        self.assertNotEqual(created.json()['id'], original['id'])
        self.assertEqual(history['items'][0]['id'], original['id'])
        self.assertEqual(history['items'][0]['status'], 'CANCELLED')

    def test_m107_statistics_facts_and_permissions(self):
        # M1-11-AC2 / M1-11-AC3: student access is denied and statistics do not identify users.
        self.book()
        cancelled=self.book(key='other',seat='s2',start=3,end=4).json()
        self.client.post('/api/v1/reservations/'+cancelled['id']+'/cancel',headers=self.headers())
        params={'startsAt':utc_text(BASE),'endsAt':utc_text(BASE+timedelta(hours=5))}
        self.assertEqual(self.client.get('/api/v1/operations',params=params,headers=self.headers()).status_code,403)
        result=self.client.get('/api/v1/operations',params=params,headers=self.headers('dev-operator')).json()
        self.assertEqual(result['totals'],{'reservations':2,'checkedIn':0,'cancelled':1,'noShows':0,'reservedHours':1.0})
        self.assertNotIn('userId',str(result))

    def test_m108_revision_tombstone_union_and_payload_identity(self):
        # M1-13-R2 through R5 and R8: revision checks and independent sources.
        first=self.block()
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(self.block().json()['appliedAt'],first.json()['appliedAt'])
        self.assertEqual(self.block(status='RELEASED').status_code,409)
        self.assertEqual(self.block(key='second').status_code,200)
        self.assertEqual(self.block(revision=2,status='RELEASED').status_code,200)
        self.assertEqual(self.book().status_code,409)
        self.assertEqual(self.block().status_code,409)
        self.assertEqual(self.block(key='second',revision=2,status='RELEASED').status_code,200)
        self.assertEqual(self.book().status_code,200)
        self.assertEqual(self.block(key='tombstone',revision=3,status='RELEASED').status_code,200)
        self.assertEqual(self.block(key='tombstone',revision=2).status_code,409)

    def test_m108_m2_conflict_m3_retains_booking_and_provenance(self):
        # M1-13-R6 / R7 / R9: reservation conflicts and writeback provenance.
        booking=self.book().json()
        response=self.block(source='m2',endsAt=self.payload()['endsAt'])
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json()['code'],'ROOM_OCCUPANCY_CONFLICT')
        self.assertEqual(self.block().status_code,200)
        self.assertEqual(self.client.get('/api/v1/reservations/'+booking['id'],headers=self.headers()).json()['status'],'RESERVED')
        self.assertEqual(self.block(source='m2',key='later',startsAt=utc_text(BASE+timedelta(hours=3)),endsAt=utc_text(BASE+timedelta(hours=4))).status_code,200)
        result=self.client.get('/api/v1/rooms/public/provenance',headers=self.headers('dev-operator')).json()
        self.assertEqual({row['sourceSystem'] for row in result['items']},{'M1','M2','M3'})

    def test_m108_service_identity_and_invalid_interval(self):
        payload={'roomId':'public','revision':1,'status':'ACTIVE','startsAt':self.payload()['startsAt'],'endsAt':self.payload()['endsAt']}
        self.assertEqual(self.client.put('/internal/v1/room-blocks/m2/id',json=payload,headers={'Authorization':'Bearer test-m3'}).status_code,403)
        self.assertEqual(self.client.put('/internal/v1/room-blocks/m2/id',json=payload).status_code,401)
        self.assertEqual(self.block(endsAt=self.payload()['startsAt']).status_code,422)
        self.assertEqual(self.block(endsAt=None).status_code,422)
        self.assertEqual(self.block(roomId='missing').status_code,404)

    def test_real_identity_fails_closed_and_validates_shape(self):
        with patch.object(dependencies,'request_d',side_effect=Problem(503,'DEPENDENCY_UNAVAILABLE','Unavailable')):
            self.assertEqual(self.search().status_code,503)
        with patch.object(dependencies,'request_d',return_value={'id':'student','permissions':['seat:reserve']}):
            self.assertEqual(self.search().status_code,503)
        self.assertEqual(self.client.get('/api/v1/settings',headers=self.headers('unknown')).status_code,401)

    def test_outbox_receipt_timestamp_is_not_delivery_timestamp(self):
        self.book()
        with patch.object(dependencies,'deliver',return_value='ACCEPTED'):
            self.assertGreater(scheduler.flush_outbox()['accepted'],0)
        with core.DB.connection() as conn:
            rows=conn.execute('SELECT * FROM outbox').fetchall()
        self.assertTrue(all(r['state']=='ACCEPTED' and r['acknowledged_at'] is not None and r['delivered_at'] is None for r in rows))

    def test_real_delivery_accepted_is_not_delivery(self):
        with patch.dict(os.environ,{'D_NOTIFICATION_TOKEN':'test'}):
            with patch.object(dependencies,'request_d',return_value={'eventId':'event','status':'accepted'}):
                self.assertEqual(dependencies.deliver('notification',{'eventId':'event'}),'ACCEPTED')


if __name__=='__main__':
    unittest.main()
