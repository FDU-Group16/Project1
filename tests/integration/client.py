"""Black-box checks over the real Web gateway. Never log credentials or response bodies."""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4


class Failure(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Failure(message)


def eventually(probe, message, timeout=75):
    deadline = time.monotonic() + timeout
    while True:
        value = probe()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise Failure(message)
        time.sleep(0.5)  # Poll async delivery, never advance a business deadline by sleeping.


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, method="GET", expected=200, *, params=None, headers=None, json_body=None):
    if params:
        url += "?" + urlencode(params)
    req = Request(url, method=method, headers=headers or {})
    if json_body is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(json_body).encode()
    try:
        response = build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=12)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read()
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            raise Failure(f"{method} {req.selector.split('?')[0]} HTTP {response.status} 未返回 JSON") from None
        allowed = (expected,) if isinstance(expected, int) else expected
        if response.status not in allowed:
            code = str(data.get("code", "")) if isinstance(data, dict) else ""
            safe = code if re.fullmatch("[A-Z0-9_]{1,64}", code) else ""
            raise Failure(f"{method} {req.selector.split('?')[0]} 预期 {expected}，实际 {response.status} {safe}")
        return data


class Client:
    def __init__(self, stack):
        self.run_id = uuid4().hex[:8]
        self.stack = stack
        self.outage = stack.outage
        self.exec_in = stack.exec_in
        self.sessions = {}
        self.expected_audits = set()
        self.today = datetime.now(timezone(timedelta(hours=8))).replace(minute=0, second=0, microsecond=0)

    def refresh(self, username):
        session = self.call("d", "POST", "/api/v1/auth/login", None,
                            json={"username": username, "password": self.stack.password})
        check(session["user"]["username"] == username and session["accessToken"], "登录用户不匹配")
        self.sessions[username] = session
        return session["user"]

    def user(self, username):
        if username not in self.sessions:
            return self.refresh(username)
        return self.sessions[username]["user"]

    def call(self, service, method, path, username, expected=200, *, params=None, headers=None, json=None):
        prefix = {"d": "/api/d", "m1": "/api/m1", "m2": "", "m3": ""}[service]
        headers = dict(headers or {})
        if username:
            self.user(username)
            headers["Authorization"] = "Bearer " + self.sessions[username]["accessToken"]
        if method != "GET":
            headers.setdefault("Idempotency-Key", str(uuid4()))
        return request(self.stack.web + prefix + path, method, expected, params=params,
                       headers=headers, json_body=json)

    def mailpit(self, path, params=None):
        return request(self.stack.web + "/mailpit/api/v1" + path, params=params)

    def room(self, code):
        items = self.call("d", "GET", "/api/v1/rooms", "room-admin")["items"]
        matches = [item for item in items if item["code"] == code and item["active"]]
        check(len(matches) == 1, f"找不到唯一可用的 {code}")
        return matches[0]

    def slot(self, day, hour, duration=2):
        start = self.today.replace(hour=hour) + timedelta(days=day)
        end = start + timedelta(hours=duration)
        return {key: value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
                for key, value in (("startsAt", start), ("endsAt", end))}

    def seats(self, room_id, slot):
        result = self.call("m1", "GET", "/api/v1/seats", "stu-cs-01", params=dict(roomId=room_id, **slot))
        check(result["userConflict"] is False, "本人预约冲突会掩盖座位上下架结果")
        check(all(item["roomId"] == room_id for item in result["items"]), "返回了其他教室的座位")
        return sorted(item["id"] for item in result["items"])

    def provenance(self, room_id, source, source_id):
        result = self.call("m1", "GET", f"/api/v1/rooms/{room_id}/provenance",
                           "ops-admin", params={"limit": 100})
        return [item for item in result["items"]
                if item["sourceSystem"] == source and item["sourceId"] == source_id]

    def audit(self, target_id, *actions):
        self.expected_audits.update((target_id, action) for action in actions)
