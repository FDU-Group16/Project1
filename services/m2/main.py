from contextlib import ExitStack, asynccontextmanager

from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import OperationalError

from services.common import create_app
from services.platform import Problem, install_errors
from services.m2 import api_applications, api_approvals
from services.m2.runtime import configured


@asynccontextmanager
async def lifespan(app):
    with ExitStack() as stack:
        try:
            app.state.applications = stack.enter_context(configured())
        except Problem:
            app.state.applications = None
        yield


app = create_app("m2-api")
app.router.lifespan_context = lifespan
install_errors(app)
app.include_router(api_applications.router, prefix="/api/m2/v1")
app.include_router(api_approvals.router, prefix="/api/m2/v1")
default_validation = app.exception_handlers[RequestValidationError]
problem_response = app.exception_handlers[Problem]


@app.exception_handler(OperationalError)
async def database_error(request, exc):
    return await problem_response(request, Problem(503, "DATABASE_UNAVAILABLE", "申请数据库暂不可用"))


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    if request.method == "POST" and request.url.path == "/api/m2/v1/applications":
        fields = [str(error["loc"][-1]) for error in exc.errors()]
        code = "INVALID_TIME_SLOT" if any(f in ("startsAt", "endsAt") for f in fields) else "VALIDATION_FAILED"
        return await problem_response(request, Problem(422, code, "请检查申请字段：" + "、".join(fields)))
    return await default_validation(request, exc)


@app.middleware("http")
async def protect_private_responses(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/m2/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response
