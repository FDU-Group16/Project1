"""Start each API and verify its process-level HTTP endpoints."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SERVICES = (("m1", 3911), ("m2", 3912), ("m3", 3913), ("d", 3914))


def check_version(service: str, base_url: str) -> None:
    expected = {
        "service": service,
        "version": os.getenv("APP_VERSION") or "dev",
        "gitSha": os.getenv("GIT_SHA") or "unknown",
        "builtAt": os.getenv("BUILT_AT") or None,
    }
    with urlopen(f"{base_url}/version", timeout=2) as response:
        if (
            response.status != 200
            or response.headers.get_content_type() != "application/json"
            or json.load(response) != expected
        ):
            raise RuntimeError(f"{service} returned unexpected version metadata")
    with urlopen(f"{base_url}/openapi.json", timeout=2) as response:
        if "/version" in json.load(response)["paths"]:
            raise RuntimeError(f"{service} publishes /version in OpenAPI")
    print(f"{service}: version check passed")


def check_service(name: str, port: int) -> None:
    base_url = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            f"services.{name}.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        for _ in range(50):
            if process.poll() is not None:
                raise RuntimeError(f"{name} exited early: {process.stdout.read()}")
            try:
                with urlopen(f"{base_url}/healthz", timeout=0.5) as response:
                    body = json.load(response)
                    if (
                        response.status == 200
                        and body.get("service") == f"{name}-api"
                        and body.get("status") == "ok"
                    ):
                        break
            except (URLError, TimeoutError, json.JSONDecodeError):
                time.sleep(0.1)
        else:
            raise RuntimeError(f"{name} did not pass health check")
        print(f"{name}-api: health check passed")
        check_version(f"{name}-api", base_url)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        if process.stdout is not None:
            process.stdout.close()


for service_name, service_port in SERVICES:
    check_service(service_name, service_port)
