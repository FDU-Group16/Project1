"""Run behavior tests against an isolated real PostgreSQL, never a production DB.

Default: create and remove a Docker container with random credentials and a
loopback-only random port. --external requires explicit TEST_* database URLs.
"""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


def docker(*args):
    result = subprocess.run(['docker', *args], capture_output=True, text=True)
    if result.returncode:
        # Never include command arguments: they can carry ephemeral passwords.
        raise RuntimeError('Docker test database command failed. Ensure Docker is running and postgres:18-alpine is available.')
    return result.stdout.strip()


def provision_m2_disposable_database(*, admin_url, port):
    """Only called for the new container owned by this run, never --external.

    A separate database/ordinary role lets the M2 guard reject shared or
    superuser test targets. Do not reuse this as a runtime provisioning entry.
    """
    password = secrets.token_hex(24)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE ROLE m2_a_test LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}')
                     .format(sql.Literal(password)))
        conn.execute('CREATE DATABASE m2_a_test OWNER m2_a_test')
        # PostgreSQL reports its container-side socket, not the published host port.
        server_endpoint = conn.execute(
            "SELECT host(inet_server_addr()) || ':' || inet_server_port()"
        ).fetchone()[0]
    return {
        'M2_TEST_DATABASE_URL': f'postgresql+psycopg://m2_a_test:{password}@127.0.0.1:{port}/m2_a_test',
        'M2_TEST_DATABASE_CONFIRM': 'm2_a_test',
        'M2_TEST_DATABASE_PORT': str(port),
        'M2_TEST_SERVER_ENDPOINT': server_endpoint or f'127.0.0.1:{port}',
    }


def prepare_d02_test_departments(env):
    """Prepare the department directory used by D-02 acceptance tests."""
    seed_env = {
        **env, "D_DATABASE_URL": env["TEST_D_DATABASE_URL"],
        "D_BOOTSTRAP_ADMIN_PASSWORD": secrets.token_hex(24),
    }
    subprocess.run(
        [sys.executable, "-m", "services.d.seed", "--profile", "prod"],
        cwd=ROOT, env=seed_env, check=True,
    )
    with psycopg.connect(env["TEST_D_DATABASE_URL"]) as conn:
        if conn.execute("SELECT to_regclass('d.departments')").fetchone()[0] is not None:
            return
        # Before D-01 lands, exercise D-02 with a minimal test directory in
        # this disposable database. Only the code lookup is needed here.
        conn.execute("CREATE TABLE d.departments (code text PRIMARY KEY)")
        conn.execute("INSERT INTO d.departments (code) VALUES ('CS'), ('EE'), ('MATH'), ('ADMIN')")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--external', action='store_true')
    args = parser.parse_args()
    env = os.environ.copy()
    container = None
    try:
        if args.external:
            env.pop('M2_TEST_SERVER_ENDPOINT', None)  # External databases must match their loopback URL.
            for service in ('M1', 'D', 'M3'):
                env[f'{service}_DATABASE_URL'] = env[f'TEST_{service}_DATABASE_URL']
            for key in ('M2_TEST_DATABASE_URL', 'M2_TEST_DATABASE_CONFIRM', 'M2_TEST_DATABASE_PORT'):
                if not env.get(key):
                    raise RuntimeError('External checks require explicit isolated M2_TEST_DATABASE_* configuration')
        else:
            env["TEST_MAILPIT_DOCKER"] = "1"  # The D suite owns and stops its own private Mailpit.
            container = 'project1-check-' + secrets.token_hex(6)
            secret, m1_password, d_password, m3_password = [secrets.token_hex(24) for _ in range(4)]
            docker('run', '--rm', '-d', '--name', container, '-e', f'POSTGRES_PASSWORD={secret}',
                   '-e', 'POSTGRES_DB=campus_test', '-p', '127.0.0.1::5432', 'postgres:18-alpine')
            for _ in range(100):
                ready = subprocess.run(['docker', 'exec', container, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres'], capture_output=True)
                if ready.returncode == 0:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError('PostgreSQL did not become ready')
            port = docker('port', container, '5432/tcp').split(':')[-1]
            env.update(DATABASE_ADMIN_URL=f'postgresql://postgres:{secret}@127.0.0.1:{port}/campus_test',
                       M1_DATABASE_PASSWORD=m1_password, D_DATABASE_PASSWORD=d_password, M3_DATABASE_PASSWORD=m3_password)
            for service, password in (('M1', m1_password), ('D', d_password), ('M3', m3_password)):
                url = f'postgresql://campus_{service.lower()}:{password}@127.0.0.1:{port}/campus_test'
                env[f'{service}_DATABASE_URL'] = env[f'TEST_{service}_DATABASE_URL'] = url
            subprocess.run([sys.executable, 'scripts/provision-databases.py'], cwd=ROOT, env=env, check=True)
            env.update(provision_m2_disposable_database(admin_url=env['DATABASE_ADMIN_URL'], port=port))
        subprocess.run([sys.executable, '-m', 'services.m2.tests.run_postgres'], cwd=ROOT, env=env, check=True)
        env.update(APP_ENV='test', M1_USE_DEV_DEPENDENCIES='1', D_USE_DEV_IDENTITY='1')
        for key in ('D_M1_TOKEN', 'M1_M2_TOKEN', 'M1_M3_TOKEN', 'M1_CHECKIN_SECRET'):
            env[key] = secrets.token_hex(32)
        prepare_d02_test_departments(env)
        integration = ROOT / 'scripts' / 'test-m1-d-integration.py'
        if integration.exists():
            subprocess.run([sys.executable, str(integration)], cwd=ROOT, env=env, check=True)
        for service in ('d', 'm1'):
            suite = ROOT / 'services' / service / 'tests'
            if not list(suite.glob('test_*.py')):
                raise RuntimeError(f'No behavior tests found for {service}')
            subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(suite), '-v'], cwd=ROOT, env=env, check=True)
        subprocess.run([sys.executable, 'scripts/test-mutations.py'], cwd=ROOT, env=env, check=True)
        # The dedicated schemas are tested sequentially; M3 fixtures clear only
        # their own disposable test rows. No consumer writes another schema.
        env.update(M3_TEST_DATABASE_URL=env['TEST_M3_DATABASE_URL'], M3_REQUIRE_POSTGRES='1', M3_REQUIRE_SCHEMA_OWNER='1', M3_TEST_ALLOW_RESET='1')
        subprocess.run([sys.executable, 'services/m3/tests/integration_real_providers.py'], cwd=ROOT, env=env, check=True)
        subprocess.run([sys.executable, 'services/m3/tests/test_accounts_integration.py'], cwd=ROOT, env=env, check=True)
        subprocess.run([sys.executable, '-m', 'pytest', 'services/m3/tests', '-q'], cwd=ROOT, env=env, check=True)
    finally:
        if container:
            subprocess.run(['docker', 'rm', '-f', container], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
