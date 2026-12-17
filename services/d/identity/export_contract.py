"""Export D-01 HTTP schemas from its router. Use --check to verify the versioned contract."""
import argparse
import json
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from .router import router


class ProblemDetails(BaseModel):
    type: str
    title: str
    status: int
    code: str
    detail: str


CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "d-identity.openapi.json"
# Concrete conflict cases exposed by each management operation.
CONFLICTS = {
    ("post", "/api/v1/users"): ["USERNAME_TAKEN", "EMAIL_TAKEN"],
    ("patch", "/api/v1/users/{user_id}"): ["EMAIL_TAKEN", "LAST_ADMIN"],
    ("post", "/api/v1/users/{user_id}/disable"): ["LAST_ADMIN"],
    ("post", "/api/v1/roles"): ["ROLE_CODE_TAKEN"],
    ("patch", "/api/v1/roles/{code}"): ["ROLE_LOCKOUT", "LAST_ADMIN"],
    ("delete", "/api/v1/roles/{code}"): ["ROLE_BUILTIN", "ROLE_IN_USE"],
}


def error_response(codes):
    return {
        "description": " / ".join(codes),
        "x-error-codes": codes,
        "content": {"application/problem+json": {"schema": {"$ref": "#/components/schemas/ProblemDetails"}}},
    }


def contract():
    app = FastAPI(title="D-01 身份与权限", version="1.0.0")
    app.include_router(router)
    document = app.openapi()
    components = document["components"]
    components["schemas"]["ProblemDetails"] = ProblemDetails.model_json_schema()
    for schema in ("HTTPValidationError", "ValidationError"):
        components["schemas"].pop(schema, None)
    # Effective login username rules are also enforced by the login service.
    components["schemas"]["LoginBody"]["properties"]["username"].update(
        minLength=3, maxLength=32, pattern=r"^[A-Za-z0-9_-]{3,32}$")
    components["schemas"]["LoginBody"]["properties"]["password"]["writeOnly"] = True
    components["securitySchemes"] = {
        "userBearer": {"type": "http", "scheme": "bearer", "description": "D-01 登录签发的用户会话令牌"},
        "serviceBearer": {"type": "http", "scheme": "bearer", "description": "仅接受 M1、M2、M3 的服务令牌"},
    }

    for path, methods in document["paths"].items():
        for method, op in methods.items():
            responses = op["responses"]
            if "422" in responses:
                responses["422"] = error_response(["VALIDATION_FAILED"])
            if path.endswith("/auth/context"):
                op["security"] = []
                continue
            if path.endswith("/auth/login"):
                op["security"] = []
                responses["401"] = error_response(["AUTH_INVALID_CREDENTIALS"])
                responses["429"] = error_response(["AUTH_RATE_LIMITED"])
                responses["429"]["headers"] = {
                    "Retry-After": {"description": "再次尝试前需等待的秒数", "schema": {"type": "integer", "minimum": 1}}}
            elif path.startswith("/internal/"):
                op["security"] = [{"serviceBearer": []}]
                op["x-allowed-callers"] = ["M1", "M2", "M3"]
                responses["401"] = error_response(["SERVICE_TOKEN_INVALID"])
            else:
                op["security"] = [{"userBearer": []}]
                responses["401"] = error_response(["AUTH_TOKEN_INVALID"])
                if path.startswith("/api/v1/users"):
                    op["x-required-permission"] = "user:manage"
                elif path.startswith(("/api/v1/roles", "/api/v1/permissions")):
                    op["x-required-permission"] = "role:manage"
                elif path == "/api/v1/repair-technicians":
                    op["x-required-permission"] = "repair:dispatch"
                if "x-required-permission" in op:
                    responses["403"] = error_response(["PERMISSION_DENIED"])

            if "{user_id}" in path:
                responses["404"] = error_response(["USER_NOT_FOUND"])
            if "{code}" in path:
                responses["404"] = error_response(["ROLE_NOT_FOUND"])
            conflicts = CONFLICTS.get((method, path))
            if conflicts:
                responses["409"] = error_response(conflicts)
            unavailable = ["DATABASE_UNAVAILABLE", "DATABASE_NOT_CONFIGURED"]
            if path.startswith("/internal/"):
                unavailable.append("SERVICE_TOKEN_NOT_CONFIGURED")
            responses["503"] = error_response(unavailable)
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check without writing")
    args = parser.parse_args()
    content = json.dumps(contract(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not CONTRACT.exists() or CONTRACT.read_text(encoding="utf-8") != content:
            raise SystemExit("D-01 contract drift. Run python -m services.d.identity.export_contract")
        print("D-01 OpenAPI contract matches current routes and models")
    else:
        CONTRACT.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
