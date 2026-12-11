"""Run M3's Chrome work-order lifecycle against isolated D-01/D-02/M1/M3 services.

Uses the same PostgreSQL database prerequisites and reset guard as
test_accounts_integration.py. Node, Vite, Chrome and Playwright must be installed.
NODE_PATH may point to an existing Playwright installation.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from services.m3.tests.integration_real_providers import ROOT, free_port
from services.m3.tests.test_accounts_integration import run


def browser_check(ports, password, port):
    node = shutil.which("node")
    vite = ROOT / "apps/web/node_modules/vite/bin/vite.js"
    if not node or not vite.is_file():
        raise RuntimeError("Install Node and the existing apps/web dependencies before running Chrome acceptance")
    subprocess.run([node, "-e", "require('playwright')"], cwd=ROOT, check=True)
    env = dict(os.environ, VITE_USE_DEV_IDENTITY="false",
               D_PROXY_TARGET=f"http://127.0.0.1:{ports['d']}",
               M1_PROXY_TARGET=f"http://127.0.0.1:{ports['m1']}",
               M3_PROXY_TARGET=f"http://127.0.0.1:{ports['m3']}")
    port = port or free_port()
    base = f"http://127.0.0.1:{port}"
    process = subprocess.Popen([node, str(vite), "--host", "127.0.0.1", "--port", str(port), "--strictPort"],
                               cwd=ROOT / "apps/web", env=env, stdout=subprocess.DEVNULL)
    try:
        with httpx.Client(timeout=0.5, trust_env=False) as client:
            for _ in range(200):
                if process.poll() is not None:
                    raise RuntimeError("Vite exited before serving the application")
                try:
                    if client.get(base).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Vite startup timed out")
        subprocess.run([node, str(ROOT / "services/m3/tests/browser-flow.cjs"), base], cwd=ROOT,
                       env=dict(env, D_DEMO_PASSWORD=password), timeout=240, check=True)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="Vite loopback port; 0 chooses a free port")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    run(browser_check=lambda ports, password: browser_check(ports, password, args.port))
