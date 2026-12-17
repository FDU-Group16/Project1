"""Real M1 -> D-01/D-02/D-03/D-04 HTTP and PostgreSQL acceptance checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def run():
    dport, mport = free_port(), free_port()
    env = os.environ.copy()
    d_url = f'http://127.0.0.1:{dport}'
    env.update(APP_ENV='test', D_BASE_URL=d_url, D_IDENTITY_URL=d_url)
    processes = []
    logs = []
    try:
        for service, port in (('d', dport), ('m1', mport)):
            log = tempfile.TemporaryFile(mode='w+')
            logs.append(log)
            process = subprocess.Popen([sys.executable, '-m', 'uvicorn', f'services.{service}.main:app',
                                        '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env,
                                       stdout=log, stderr=subprocess.STDOUT)
            processes.append(process)
            for _ in range(100):
                if process.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(f'{service} failed to start: {log.read()}')
                try:
                    if httpx.get(f'http://127.0.0.1:{port}/healthz', timeout=0.5).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.05)
            else:
                raise RuntimeError(f'{service} readiness timed out')

        sessions = {}
        def request(service, method, path, token='stu-cs-01', expected=200, **kwargs):
            port = dport if service == 'd' else mport
            bearer = sessions.get(token, {}).get('accessToken', token)
            headers = {'Authorization': f'Bearer {bearer}', **kwargs.pop('headers', {})}
            response = httpx.request(method, f'http://127.0.0.1:{port}{path}', headers=headers, timeout=10, **kwargs)
            assert response.status_code == expected, (method, path, response.status_code, response.text)
            return response.json() if response.content else None

        for account in ('stu-cs-01', 'stu-ee-01', 'room-admin', 'ops-admin', 'sysadmin'):
            sessions[account] = request('d', 'POST', '/api/v1/auth/login', None,
                                        json={'username': account, 'password': env['D_DEMO_PASSWORD']})
        assert request('d', 'GET', '/api/v1/auth/me')['id'] == sessions['stu-cs-01']['user']['id']

        room_body = {'code': 'HTTP-' + uuid4().hex[:8].upper(), 'building': 'Test', 'floor': 1,
                     'roomType': 'STUDY_ROOM', 'capacity': 40, 'seatReservable': True, 'roomReservable': False, 'name': 'HTTP integration ' + uuid4().hex[:8], 'departmentId': None,
                     'openHour': 0, 'closeHour': 24, 'weekdays': list(range(7)), 'active': True}
        room = request('d', 'POST', '/api/v1/rooms', 'room-admin', expected=201, json=room_body)
        room_id = room['id']
        seat = request('d', 'POST', f'/api/v1/rooms/{room_id}/seats', 'room-admin', expected=201,
                       json={'number': 'HTTP-01', 'socketType': 'FIXED', 'active': True})
        private = request('d', 'POST', '/api/v1/rooms', 'room-admin', expected=201,
                          json={**room_body, 'code': room_body['code'] + '-EE', 'departmentId': 'ee'})
        request('d', 'GET', '/api/v1/rooms/' + private['id'])
        assert request('d', 'GET', f"/api/v1/rooms/{private['id']}/seats")['items'] == []
        start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=2, minute=0, second=0, microsecond=0)
        def stamp(value):
            return value.isoformat().replace('+00:00', 'Z')
        interval = {'startsAt': stamp(start), 'endsAt': stamp(start + timedelta(hours=1))}
        query = {**interval, 'roomId': room_id, 'hasSocket': 'true'}
        seats = request('m1', 'GET', '/api/v1/seats', params=query)['items']
        assert seat['id'] in [item['id'] for item in seats]
        assert request('m1', 'GET', '/api/v1/seats', params={**query, 'roomId': private['id']})['items'] == []
        booking = {**interval, 'roomId': room_id, 'seatId': seat['id']}
        key = str(uuid4())
        created = request('m1', 'POST', '/api/v1/reservations', json=booking, headers={'Idempotency-Key': key})
        replay = request('m1', 'POST', '/api/v1/reservations', json=booking, headers={'Idempotency-Key': key})
        assert replay['id'] == created['id']
        request('m1', 'GET', '/api/v1/reservations/' + created['id'], 'stu-ee-01', expected=404)
        request('m1', 'POST', '/api/v1/reservations', 'stu-ee-01', expected=409,
                json=booking, headers={'Idempotency-Key': str(uuid4())})
        block = {**interval, 'roomId': room_id, 'revision': 1, 'status': 'ACTIVE'}
        source = str(uuid4())
        request('m1', 'PUT', '/internal/v1/room-blocks/m2/' + source, os.environ['M1_M2_TOKEN'], expected=409, json=block)
        for suffix in ('a', 'b'):
            request('m1', 'PUT', '/internal/v1/room-blocks/m3/' + source + suffix, os.environ['M1_M3_TOKEN'], json=block)
        # M3 does not silently cancel pre-existing student reservations.
        assert request('m1', 'GET', '/api/v1/reservations/' + created['id'])['status'] == 'RESERVED'
        request('m1', 'POST', '/api/v1/reservations/' + created['id'] + '/cancel')
        request('m1', 'PUT', '/internal/v1/room-blocks/m3/' + source + 'a', os.environ['M1_M3_TOKEN'],
                json={**block, 'revision': 2, 'status': 'RELEASED'})
        assert request('m1', 'GET', '/api/v1/seats', params=query)['items'] == []
        request('m1', 'PUT', '/internal/v1/room-blocks/m3/' + source + 'b', os.environ['M1_M3_TOKEN'],
                json={**block, 'revision': 2, 'status': 'RELEASED'})
        assert request('m1', 'GET', '/api/v1/seats', params=query)['items']
        request('m1', 'PUT', '/internal/v1/room-blocks/m3/' + source + 'b', os.environ['M1_M3_TOKEN'], expected=409, json=block)
        provenance = request('m1', 'GET', f'/api/v1/rooms/{room_id}/provenance', 'ops-admin')['items']
        assert {'M1', 'M3'} <= {item['sourceSystem'] for item in provenance}

        def compete(account):
            response = httpx.post(f'http://127.0.0.1:{mport}/api/v1/reservations', json=booking,
                                  headers={'Authorization': 'Bearer ' + sessions[account]['accessToken'],
                                           'Idempotency-Key': str(uuid4())}, timeout=10)
            return account, response
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(compete, ('stu-cs-01', 'stu-ee-01')))
        assert sorted(response.status_code for _, response in results) == [200, 409]
        owner, successful = next((account, response) for account, response in results if response.status_code == 200)
        active = successful.json()
        subprocess.run([sys.executable, '-c', (
            'from datetime import datetime; from services.m1.scheduler import process_due, flush_outbox; '
            f'at = datetime.fromisoformat({stamp(start - timedelta(minutes=15))!r}); '
            'process_due(at); first = flush_outbox(at); assert first["accepted"] > 0 and first["failed"] == 0, first; '
            'assert flush_outbox(at)["accepted"] == 0'
        )], cwd=ROOT, env=env, check=True)
        inbox = request('d', 'GET', '/api/v1/notifications', owner)['items']
        reminders = [item for item in inbox if item['link'] == '/m1/reservations/' + active['id']]
        assert len(reminders) == 1 and reminders[0]['category'] == 'M1_REMINDER_BEFORE_START'
        audits = request('d', 'GET', '/api/v1/audit-events', 'sysadmin',
                         params={'targetId': active['id']})['items']
        assert any(event['action'] == 'm1.reservation.create' and event['actor']['id'] == active['userId']
                   for event in audits)
        assert request('d', 'GET', '/api/v1/audit-events', 'sysadmin', params={'targetId': room_id})['items']
        request('d', 'POST', '/api/v1/auth/logout', 'room-admin', expected=204)
        request('m1', 'GET', '/api/v1/settings', 'room-admin', expected=401)

        # Credentials enforce schema separation, beyond an application convention.
        for service, other, table in (('M1', 'd', 'rooms'), ('D', 'm1', 'reservations')):
            try:
                with psycopg.connect(os.environ[f'{service}_DATABASE_URL']) as conn:
                    conn.execute(f'SELECT * FROM {other}.{table} LIMIT 1')
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError('Service role can access another schema')

        processes[0].terminate()
        processes[0].wait(timeout=5)
        request('m1', 'GET', '/api/v1/seats', expected=503, params={**query, 'startsAt': stamp(start + timedelta(hours=3)), 'endsAt': stamp(start + timedelta(hours=4))})
        print('PASS real D-01/D-02/D-03/D-04 HTTP: login and revocation, booking and concurrent conflict, notification and audit delivery, schema isolation and provider outage.')
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for log in logs:
            log.close()


if __name__ == '__main__':
    run()
