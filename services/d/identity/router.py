"""D-01 user authentication and service-authenticated user directory."""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from services.platform import Problem, require_service_caller

from . import auth
from .admin import admin_router

router = APIRouter(route_class=auth.IdentityRoute, tags=["D-01 身份"])
router.include_router(admin_router)


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: Annotated[str, Field(min_length=1, max_length=100)]
    password: Annotated[str, Field(min_length=1, max_length=200)]


class LoginContext(BaseModel):
    mode: Literal["password"]


class DirectoryEntry(BaseModel):
    id: str
    displayName: str
    departmentId: str
    permissions: list[str]


class PublicIdentity(DirectoryEntry):
    testAccount: Literal[False]


class TechnicianList(BaseModel):
    items: list[PublicIdentity]


class DirectoryList(BaseModel):
    items: list[DirectoryEntry]


class SessionRole(BaseModel):
    code: str
    name: str


class SessionUser(PublicIdentity):
    username: str
    userType: Literal["STUDENT", "STAFF"]
    departmentName: str
    roles: list[SessionRole]
    sessionExpiresAt: datetime


class LoginResult(BaseModel):
    accessToken: str
    expiresAt: datetime
    user: SessionUser


class DirectoryDetail(BaseModel):
    id: str
    displayName: str
    departmentId: str
    email: str | None
    status: Literal["ACTIVE"]


@router.get("/api/v1/auth/context", response_model=LoginContext)
def context():
    return {"mode": "password"}


@router.post("/api/v1/auth/login", response_model=LoginResult)
def login(request: Request, body: LoginBody):
    return auth.login(request, body.username, body.password)


@router.get("/api/v1/auth/me", response_model=SessionUser)
def current(request: Request):
    return auth.current_user(request)


@router.post("/api/v1/auth/logout", status_code=204)
def logout(request: Request):
    auth.logout(request)
    return Response(status_code=204)


@router.get("/api/v1/repair-technicians", response_model=TechnicianList)
def technicians(request: Request):
    actor = auth.current_user(request)
    if "repair:dispatch" not in actor["permissions"]:
        raise Problem(403, "PERMISSION_DENIED", "仅维修管理员可访问维修人员目录")
    return {"items": [dict(row, testAccount=False) for row in auth.directory(permission="repair:work")]}


@router.get("/internal/v1/users", response_model=DirectoryList)
def users(request: Request, permission: str | None = None, departmentId: str | None = None):
    require_service_caller(request, "D", ("M1", "M2", "M3"))
    return {"items": auth.directory(permission, departmentId)}


@router.get("/internal/v1/users/{user_id}", response_model=DirectoryDetail)
def user_details(request: Request, user_id: str):
    require_service_caller(request, "D", ("M1", "M2", "M3"))
    with auth.db.connection() as conn:
        row = conn.execute("""SELECT id, display_name AS "displayName", department_id AS "departmentId",
                                     email, status FROM users WHERE id=%s AND status='ACTIVE'""", (user_id,)).fetchone()
    if not row:
        raise Problem(404, "USER_NOT_FOUND", "用户不存在")
    return row
