"""Ephemeral deployment of staging images. No host database, .env or shared Compose project."""
from contextlib import contextmanager
import os
import re
from pathlib import Path
from secrets import token_hex
import subprocess

from client import Failure, check


ROOT = Path(__file__).resolve().parents[2]
DB_KEYS = ("D", "M1", "M2", "M3", "M2_MIGRATION")
API_PORTS = {"d-api": 3104, "m1-api": 3101, "m2-api": 3102, "m3-api": 3103}


def settings(sha):
    # No inherited URLs, Compose settings, service credentials or public endpoints.
    env = {key: os.environ[key] for key in ("PATH", "HOME", "DOCKER_CONFIG", "DOCKER_HOST", "DOCKER_CONTEXT",
                                             "XDG_RUNTIME_DIR", "TMPDIR") if key in os.environ}
    env.update(DEPLOY_SHA=sha or "ci",
               IT_API_IMAGE=f"campus-resource-d:{sha}" if sha else "campus-resource-api:ci",
               IT_WEB_IMAGE=f"campus-resource-web:{sha or 'ci'}",
               IT_POSTGRES_IMAGE=f"campus-resource-postgres:{sha}" if sha else "postgres:18-alpine")
    for key in ("POSTGRES_PASSWORD", "D_DEMO_PASSWORD", "D_BOOTSTRAP_ADMIN_PASSWORD", "M1_CHECKIN_SECRET",
                "D_M1_TOKEN", "D_M2_TOKEN", "D_M3_TOKEN", "M1_M2_TOKEN", "M3_M1_TOKEN"):
        env[key] = token_hex(32)
    for key in DB_KEYS:
        driver = "postgresql+psycopg" if key.startswith("M2") else "postgresql"
        role = "m2_migrator" if key == "M2_MIGRATION" else key.lower()
        env[key + "_DATABASE_URL"] = f"{driver}://campus_{role}:{token_hex(32)}@postgres:5432/campus"
    return env


class Stack:
    def __init__(self, sha):
        self.project = "campus-it-" + token_hex(8)
        self.env = settings(sha)
        self.password = self.env["D_DEMO_PASSWORD"]

    def compose(self, *args, stdin=None, extra=None, timeout=120):
        command = ["docker", "compose", "--env-file", os.devnull, "-p", self.project,
                   "-f", "compose.staging.yaml", "-f", "tests/integration/compose.yaml", *args]
        result = subprocess.run(command, cwd=ROOT, env={**self.env, **(extra or {})},
                                text=True, input=stdin, capture_output=True, timeout=timeout)
        if result.returncode:
            step = args[0] + (" " + args[2] if args[0] == "exec" else "")
            # Raw Docker/driver diagnostics may contain DB URLs. Report only the stage and exit code.
            detail = re.sub(r"[0-9a-f]{64}", "***", result.stderr[-450:]) if args[0] in {"up", "config", "start", "down"} else ""
            raise Failure(f"{self.project} compose {step} 失败，退出码 {result.returncode} {detail}")
        return result.stdout.strip()

    def exec_in(self, service, *args):
        return self.compose("exec", "-T", service, *args)

    def endpoint(self, service, port):
        address = self.compose("port", service, str(port))
        check(address.startswith("127.0.0.1:"), "临时端口未绑定回环地址")
        return "http://" + address

    def ready(self, services):
        # Probe inside the isolated network. The public gateway deliberately hides /healthz.
        probe = """import json,sys,time,urllib.request
for url in sys.argv[2:]:
    until = time.monotonic() + 30
    while True:
        try:
            with urllib.request.urlopen(url, timeout=2) as result:
                if result.status == 200:
                    break
        except OSError:
            pass
        if time.monotonic() >= until:
            sys.exit(1)
        time.sleep(0.5)
    if sys.argv[1] != "ci":
        with urllib.request.urlopen(url.replace("/healthz", "/version"), timeout=3) as response:
            if json.load(response)["gitSha"] != sys.argv[1]:
                sys.exit(2)
"""
        urls = [f"http://{service}:{API_PORTS[service]}/healthz" for service in services]
        self.exec_in("d-api", "python", "-c", probe, self.env["DEPLOY_SHA"], *urls)

    @contextmanager
    def outage(self, service):
        check(service in ("d-api", "m1-api"), "仅允许模拟隔离 D 或 M1 不可用")
        self.compose("stop", "-t", "5", service)
        try:
            yield
        finally:
            self.compose("start", service)
            self.ready([service])

    def start(self):
        self.compose("up", "-d", "--no-build", "--pull", "never", "--wait", "postgres", "mailpit")
        print("初始化独立服务账号、数据库迁移与演示数据", flush=True)
        run = ("run", "--rm", "--no-deps", "-T", "--pull", "never")
        keys = ["POSTGRES_PASSWORD", *(k + "_DATABASE_URL" for k in DB_KEYS)]
        data = "".join(f"{key}={self.env[key]}\n" for key in keys)
        self.compose(*run, "-v", f"{ROOT}/docker/provision-service-databases.py:/provision.py:ro",
                     "d-api", "python", "/provision.py", stdin=data)
        for name in ("d", "m1", "m2", "m3"):
            print(f"迁移 {name}", flush=True)
            extra = {"M2_DATABASE_URL": self.env["M2_MIGRATION_DATABASE_URL"]} if name == "m2" else {}
            self.compose(*run, name + "-api", "python", "-m", f"services.{name}.migrate", extra=extra)
        self.compose(*run, "d-api", "python", "-m", "services.d.seed", "--profile", "demo")
        self.compose("up", "-d", "--no-build", "--pull", "never")
        self.ready(API_PORTS)
        self.web = self.endpoint("web", 80)
        # Exercise exactly the same authenticated read-only business checks used on shared staging.
        smoke = (ROOT / "scripts/verify-staging-test-accounts.py").read_text()
        self.compose("exec", "-T", "d-api", "python", "-", stdin=smoke)


@contextmanager
def disposable(sha):
    stack = Stack(sha)
    print(f"启动隔离部署 {stack.project}，镜像版本 {sha or 'ci'}", flush=True)
    stack.compose("config", "--quiet")
    try:
        stack.start()
        yield stack
    finally:
        stack.compose("down", "--volumes", "--timeout", "5")
        print(f"已清理 {stack.project} 及临时卷", flush=True)
