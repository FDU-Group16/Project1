"""HTTP boundaries shared by the M2 application and approval services."""
from dataclasses import dataclass
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator
from services.platform import Problem


class User(BaseModel):
    model_config = ConfigDict(strict=True)
    id: str = Field(min_length=1)
    displayName: str = Field(min_length=1)
    departmentId: str | None
    permissions: list[str]


class Room(BaseModel):
    model_config = ConfigDict(strict=True)
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    code: str = Field(min_length=1)
    departmentId: str | None
    building: str
    facilities: list[str]
    capacity: int = Field(ge=1)
    active: bool
    retired: bool
    roomReservable: bool
    openHour: int = Field(ge=0, le=23)
    closeHour: int = Field(ge=1, le=24)
    weekdays: list[int] = Field(min_length=1, max_length=7)

    @model_validator(mode="after")
    def check_opening_schedule(self):
        if self.openHour >= self.closeHour:
            raise ValueError("Invalid opening hours")
        if len(set(self.weekdays)) != len(self.weekdays) or any(d not in range(7) for d in self.weekdays):
            raise ValueError("Invalid opening weekdays")
        return self


@dataclass(frozen=True)
class Delivery:
    success: bool
    retry: bool = False
    code: str = ""
    conflict: bool = False
    count: int | None = None


class Clients:
    def __init__(self, d_url, m1_url, d_token, m1_token):
        self.d = httpx.Client(base_url=d_url, timeout=2, follow_redirects=False, trust_env=False)
        self.m1 = httpx.Client(base_url=m1_url, timeout=3, follow_redirects=False, trust_env=False)
        self.d_auth = {"Authorization": "Bearer " + d_token}
        self.m1_auth = {"Authorization": "Bearer " + m1_token}

    def close(self):
        self.d.close()
        self.m1.close()

    def _get(self, path, model, *, params=None, bearer=None, many=False):
        try:
            r = self.d.get(path, headers=self.d_auth if bearer is None else {"Authorization": bearer}, params=params)
            if r.status_code == 401 and bearer is not None:
                raise Problem(401, "UNAUTHORIZED", "请先登录")
            if r.status_code == 404 and model is Room and not many:
                raise Problem(422, "ROOM_NOT_APPLICABLE", "教室不存在")
            if r.status_code != 200:
                raise ValueError()
            data = r.json()
            if many:
                if not isinstance(data["items"], list):
                    raise ValueError()
                return [model.model_validate(item) for item in data["items"]]
            return model.model_validate(data)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise Problem(503, "DEPENDENCY_UNAVAILABLE", "身份或教室服务暂不可用") from None

    def identity(self, bearer):
        if not bearer or not bearer.startswith("Bearer ") or not bearer[7:].strip():
            raise Problem(401, "UNAUTHORIZED", "请先登录")
        return self._get("/api/v1/auth/me", User, bearer=bearer)

    def rooms(self, bearer):
        return self._get("/api/v1/rooms", Room, bearer=bearer, params={"roomReservable": "true"}, many=True)

    def room(self, room_id):
        if room_id in (".", ".."):
            raise Problem(422, "ROOM_NOT_APPLICABLE", "教室编号无效")
        room = self._get("/internal/v1/rooms/" + quote(room_id, safe=""), Room)
        if room.id != room_id:
            raise Problem(503, "DEPENDENCY_UNAVAILABLE", "教室资料异常")
        return room

    def approvers(self, permission, department_id=None):
        params = {"permission": permission}
        if department_id is not None:
            params["departmentId"] = department_id
        users = self._get("/internal/v1/users", User, params=params, many=True)
        return sorted({u.id for u in users if permission in u.permissions and
                       (department_id is None or u.departmentId == department_id)})

    def deliver(self, kind, app_id, payload):
        from datetime import datetime
        try:
            if kind == "M1_BLOCK":
                r = self.m1.put(f"/internal/v1/room-blocks/m2/{app_id}", headers=self.m1_auth, json=payload)
            else:
                endpoint = {"AUDIT": "audit-events", "NOTIFICATION": "notifications"}[kind]
                r = self.d.post("/internal/v1/" + endpoint, headers=self.d_auth, json=payload)
        except httpx.HTTPError:
            return Delivery(False, True, "TRANSPORT_ERROR")
        if r.status_code in (502, 503, 504):
            return Delivery(False, True, f"HTTP_{r.status_code}")
        try:
            body = r.json()
            if not isinstance(body, dict):
                raise ValueError()
            if kind == "M1_BLOCK" and r.status_code == 409 and payload["status"] == "ACTIVE" and body.get("code") in (
                    "ROOM_OCCUPANCY_CONFLICT", "ROOM_HAS_RESERVATIONS"):
                n = body.get("count")
                return Delivery(False, code="ROOM_HAS_PERSONAL_RESERVATIONS", conflict=True,
                                count=n if type(n) is int and n > 0 else None)
            if kind == "M1_BLOCK" and r.status_code == 200:
                expected = dict(sourceSystem="M2", sourceId=str(app_id), roomId=payload["roomId"],
                                revision=payload["revision"], status=payload["status"])
                if type(body.get("revision")) is not int or any(body.get(k) != v for k,v in expected.items()):
                    raise ValueError()
                for key in ("startsAt", "endsAt", "appliedAt"):
                    if not body[key].endswith("Z"):
                        raise ValueError()
                    stamp = datetime.fromisoformat(body[key])
                    if key in payload and stamp != datetime.fromisoformat(payload[key]):
                        raise ValueError()
                return Delivery(True)
            if kind != "M1_BLOCK" and r.status_code in (200, 202):
                if body.get("eventId") != payload["eventId"] or body.get("status") != "accepted":
                    raise ValueError()
                if kind == "NOTIFICATION" and not (isinstance(body.get("notificationId"), str) and body["notificationId"]):
                    raise ValueError()
                return Delivery(True)
        except (ValueError, KeyError, AttributeError, TypeError):
            return Delivery(False, r.status_code in (200,202), "INVALID_RECEIPT")
        return Delivery(False, code=f"HTTP_{r.status_code}")
