"""Verify public role switching through the staging Web gateway with no password."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
from urllib import error, parse, request
from uuid import uuid4

ACCOUNTS = (
    "stu-cs-01", "stu-cs-02", "stu-ee-01", "leader-cs", "teacher-cs", "approver-cs",
    "approver-ee", "venue-admin", "room-admin", "ops-admin", "dispatcher", "tech-01",
    "tech-02", "sysadmin",
)
SANDBOX_AUTH = "/test/api/d/api/v1/auth"


def http_client(origin):
    client = request.build_opener(request.ProxyHandler({}))

    def call(method, path, expected, token=None, body=None, *, idempotency_key=None):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = request.Request(origin + path, data=data, headers=headers, method=method)
        try:
            response = client.open(req, timeout=12)
        except error.HTTPError as exc:
            response = exc
        with response:
            if response.status != expected:
                raise RuntimeError(f"{method} {path.split('?')[0]} returned {response.status}; expected {expected}")
            if expected in (200, 201):
                return json.load(response)

    return call


def verify_shared_order(origin):
    # Each client opens its own public role session. Only run the write on a local fixture.
    reporter = http_client(origin)
    dispatcher = http_client(origin)
    orders = "/test/api/m3/v1/work-orders"
    with ExitStack() as cleanup:
        def choose(client, name):
            session = client("POST", "/test/session", 200, body={"username": name})
            token = session["accessToken"]
            cleanup.callback(client, "POST", SANDBOX_AUTH + "/logout", 204, token)
            return token

        reporter_token = choose(reporter, "stu-cs-01")
        dispatcher_token = choose(dispatcher, "dispatcher")
        rooms = reporter("GET", "/test/api/m3/v1/rooms", 200, reporter_token)["items"]
        room = rooms[0]
        stamp = str(uuid4())
        created = reporter("POST", orders, 201, reporter_token, {
            "roomId": room["id"], "category": "other", "title": "QA " + stamp,
            "description": "Two independent role sessions share this disposable test record.",
        }, idempotency_key=stamp)
        path = orders + "/" + created["id"]
        try:
            pending = dispatcher("GET", orders + "?" + parse.urlencode({"q": stamp}), 200, dispatcher_token)
            assert [item["id"] for item in pending["items"]] == [created["id"]]
            viewed = dispatcher("GET", path, 200, dispatcher_token)
            assert viewed["title"] == created["title"] and viewed["status"] == "SUBMITTED"
        finally:
            reporter("POST", path + "/cancel", 200, reporter_token,
                     {"version": created["version"], "note": "Local QA complete."})
        assert dispatcher("GET", path, 200, dispatcher_token)["status"] == "CANCELLED"
    print("A student created a work order; a separate dispatcher saw it and its cancellation.")


def verify(origin):
    call = http_client(origin)
    token = None
    roles = set()
    call("POST", "/test/session", 403, body={"username": "admin"})
    try:
        for name in ACCOUNTS:
            old = token
            session = call("POST", "/test/session", 200, old, {"username": name})
            token = session["accessToken"]
            user = call("GET", SANDBOX_AUTH + "/me", 200, token)
            assert user["username"] == name
            roles.update(role["code"] for role in user["roles"])
            if old:
                call("GET", SANDBOX_AUTH + "/me", 401, old)
            if name == "stu-cs-01":
                call("GET", "/test/api/d/api/v1/users?limit=1", 403, token)
                tomorrow = (datetime.now(timezone(timedelta(hours=8))) + timedelta(days=1)).date()
                query = parse.urlencode({"startsAt": f"{tomorrow}T02:00:00Z",
                                         "endsAt": f"{tomorrow}T04:00:00Z", "socket": "ANY"})
                seats = call("GET", "/test/api/m1/api/v1/seats?" + query, 200, token)
                assert isinstance(seats["items"], list)
                print(f"Sandbox M1 search returned {len(seats['items'])} seats.")
            if name == "sysadmin":
                call("GET", "/test/api/d/api/v1/users?limit=1", 200, token)
                call("GET", "/api/d/api/v1/auth/me", 401, token)
        assert len(roles) == 10
    finally:
        if token:
            call("POST", SANDBOX_AUTH + "/logout", 204, token)
    call("GET", SANDBOX_AUTH + "/me", 401, token)
    print("14 sandbox accounts, 10 roles, revocation and main-site token isolation verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Staging or isolated test gateway origin, with no path")
    parser.add_argument("--local-shared-write", action="store_true",
                        help="Create and cancel one work order on a disposable loopback fixture.")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    target = parse.urlsplit(origin)
    if target.scheme not in {"http", "https"} or not target.hostname or target.username or target.password or target.path or target.query or target.fragment:
        parser.error("Pass an HTTP origin without a path or credentials")
    if args.local_shared_write and target.hostname not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("--local-shared-write requires a disposable loopback fixture")
    verify(origin)
    if args.local_shared_write:
        verify_shared_order(origin)
