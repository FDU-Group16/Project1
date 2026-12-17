"""Run built M2 pages in Chrome against the applicant router, PG and HTTP providers."""
import os
import socket
import subprocess
import sys
import time

import httpx
import threading
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

from services.m2.tests.test_applicant_api import ApplicantTests


def main():
    dist = Path("apps/web/dist").resolve()
    if not (dist / "index.html").is_file():
        raise RuntimeError("Build apps/web before browser verification")
    with ExitStack() as stack:
        stack.callback(ApplicantTests.doClassCleanups)
        ApplicantTests.setUpClass()
        case = ApplicantTests()
        stack.callback(case.doCleanups)
        case.setUp()
        case.now = datetime.now(UTC)
        provider = f"http://127.0.0.1:{case.d.server.server_port}"
        env = os.environ | {"M2_DATABASE_URL": os.environ["M2_TEST_DATABASE_URL"],
                            "D_BASE_URL": provider, "M1_BASE_URL": provider,
                            "D_M2_TOKEN": case.d.token, "M1_M2_TOKEN": case.d.token,
                            "M2_WORKER_INTERVAL_SECONDS": "1"}
        def launch(args, **kwargs):
            proc = subprocess.Popen([sys.executable, "-m", *args], env=env, **kwargs)
            def stop():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            stack.callback(stop)
            return proc

        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        sock.listen(16)
        backend = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server_process = launch(["uvicorn", "services.m2.main:app", "--fd", str(sock.fileno()),
                                 "--no-access-log"], pass_fds=(sock.fileno(),))
        api = stack.enter_context(httpx.Client(base_url=backend, trust_env=False))
        for _ in range(50):
            try:
                if api.get("/healthz", timeout=0.3).status_code == 200:
                    break
            except httpx.HTTPError:
                if server_process.poll() is not None:
                    raise RuntimeError("M2 API exited during startup")
                time.sleep(0.1)
        else:
            raise RuntimeError("M2 API startup timed out")
        launch(["services.m2.worker"])

        class Pages(SimpleHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def api(self):
                headers = {"Authorization": self.headers.get("Authorization", "")}
                for name in ("Content-Type", "Idempotency-Key"):
                    if name in self.headers:
                        headers[name] = self.headers[name]
                data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if self.path.startswith("/api/d/"):
                    response = case.service.clients.d.get(self.path.removeprefix("/api/d"), headers=headers)
                else:
                    response = api.request(self.command, self.path, headers=headers, content=data)
                self.send_response(response.status_code)
                self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.end_headers()
                self.wfile.write(response.content)

            do_POST = api

            def do_GET(self):
                if self.path.startswith("/api/"):
                    return self.api()
                if self.path.startswith("/m2"):
                    self.path = "/index.html"
                super().do_GET()

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Pages, directory=str(dist)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        start = (case.now.astimezone(ZoneInfo("Asia/Shanghai")) + timedelta(days=2)).replace(hour=10, minute=0)
        env = os.environ | {"M2_BROWSER_FIXTURE_TOKEN": case.owner, "M2_BROWSER_START": start.strftime("%Y-%m-%dT%H:00"),
                            "M2_BROWSER_END": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00")}
        for script in ("home", "draft"):
            subprocess.run(["node", f"apps/web/src/modules/m2/tests/{script}.browser.cjs",
                            f"http://127.0.0.1:{server.server_port}"], env=env, check=True, timeout=120)


if __name__ == "__main__":
    main()
