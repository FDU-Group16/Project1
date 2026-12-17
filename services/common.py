"""Process-level HTTP shell shared by the four services."""

import os

from fastapi import FastAPI


def create_app(service_name: str) -> FastAPI:
    app = FastAPI(title=service_name, version="0.1.0")

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"service": service_name, "status": "ok"}

    install_version(app, service_name)
    return app


def install_version(app: FastAPI, service_name: str) -> None:
    @app.get("/version", include_in_schema=False)
    def version() -> dict[str, str | None]:
        return {
            "service": service_name,
            "version": os.getenv("APP_VERSION") or "dev",
            "gitSha": os.getenv("GIT_SHA") or "unknown",
            "builtAt": os.getenv("BUILT_AT") or None,
        }
