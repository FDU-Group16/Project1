from contextlib import contextmanager
import os

from services.platform import Problem
from services.m2.application_service import Applications
from services.m2.clients import Clients
from services.m2.db import create_m2_engine, create_session_factory


@contextmanager
def configured():
    names = ("M2_DATABASE_URL", "D_BASE_URL", "M1_BASE_URL", "D_M2_TOKEN", "M1_M2_TOKEN")
    if not all(os.getenv(key) for key in names):
        raise Problem(503, "DEPENDENCY_UNAVAILABLE", "M2 服务尚未配置")
    url = os.environ["M2_DATABASE_URL"]
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_m2_engine(url)
    clients = Clients(*(os.environ[key] for key in names[1:]))
    try:
        yield Applications(create_session_factory(engine), clients)
    finally:
        clients.close()
        engine.dispose()
