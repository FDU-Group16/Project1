"""M2A-2 ASGI acceptance against real PostgreSQL and loopback HTTP providers."""
import json
import os
import secrets
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID, uuid4
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from services.platform import utc_text
from services.m2.application_service import Applications
from services.m2.clients import Clients
from services.m2.delivery import BACKOFF, drain
from services.m2.main import app
from services.m2.models import Application, ApplicationEvent, ApprovalTask, Outbox, SubmissionKey
from services.m2.tests import test_applications_postgres as dbtests


class Providers:
    def __init__(self, case):
        self.calls, self.events = [], []
        self.mode, self.missing, self.department = 200, False, None
        self.identity_status = 200
        self.conflict_code = "ROOM_OCCUPANCY_CONFLICT"
        self.receipt_revision = None
        self.token = secrets.token_hex(24)
        self.users = {secrets.token_hex(16): (case.prefix + name, permissions) for name, permissions in (
            ("owner", ["application:create"]), ("other", ["application:create"]),
            ("student", []), ("venue", ["approval:venue"]))}
        self.room = dict(id=case.prefix, name="测试教室", code="H2-301", departmentId=None,
                         building="H2", facilities=["投影"], capacity=30, active=True, retired=False,
                         roomReservable=True, openHour=0, closeHour=24, weekdays=list(range(7)))
        state = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, status, data):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

            def do_GET(self):
                bearer = self.headers.get("Authorization", "").removeprefix("Bearer ")
                if self.path.startswith("/api/v1/"):
                    if bearer not in state.users:
                        return self.reply(401,{})
                    uid, rights = state.users[bearer]
                    if self.path == "/api/v1/auth/me":
                        return self.reply(state.identity_status, dict(id=uid, permissions=rights, displayName="测试用户", departmentId="CS"))
                    if self.path == "/api/v1/rooms?roomReservable=true":
                        return self.reply(200, {"items":[state.room]})
                if bearer != state.token:
                    return self.reply(401,{})
                if self.path == "/internal/v1/rooms/" + case.prefix:
                    return self.reply(200,state.room)
                if self.path.startswith("/internal/v1/users?"):
                    from urllib.parse import parse_qs,urlsplit
                    params = parse_qs(urlsplit(self.path).query)
                    permission = params["permission"][0]
                    if permission == "approval:dept" and params.get("departmentId") != ["CS"]:
                        return self.reply(422,{})
                    return self.reply(200, {"items":[] if state.missing else [dict(id=case.prefix+permission,
                        displayName="审批人", permissions=[permission], departmentId="CS")]})
                self.reply(404,{})

            def write(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.headers.get("Authorization") != "Bearer "+state.token:
                    return self.reply(401,{})
                if self.path.startswith("/internal/v1/room-blocks/m2/"):
                    state.calls.append(data)
                    if state.mode == 200:
                        return self.reply(200, data | dict(revision=state.receipt_revision or data["revision"], sourceSystem="M2", sourceId=self.path.rsplit("/",1)[1], appliedAt=utc_text(case.now)))
                    return self.reply(state.mode, {"code":state.conflict_code if state.mode==409 else "UPSTREAM"})
                if self.path in ("/internal/v1/notifications","/internal/v1/audit-events"):
                    state.events.append(data)
                    return self.reply(202,dict(eventId=data["eventId"],status="accepted",notificationId=str(uuid4())))
                self.reply(404,{})
            do_PUT = do_POST = write

        self.server = ThreadingHTTPServer(("127.0.0.1",0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


@unittest.skipUnless(os.getenv("M2_TEST_DATABASE_URL"), "explicit disposable PostgreSQL required")
class ApplicantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dbtests.ApplicationStorageTests.setUpClass.__func__(cls)

    def setUp(self):
        self.prefix = uuid4().hex
        self.now = datetime(2027, 1, 4, 1, tzinfo=UTC)
        self.d = Providers(self)
        self.addCleanup(self.d.close)
        url = f"http://127.0.0.1:{self.d.server.server_port}"
        clients = Clients(url,url,self.d.token,self.d.token)
        self.addCleanup(clients.close)
        self.service = Applications(self.factory, clients, lambda:self.now)
        self.web = TestClient(app)
        self.addCleanup(self.web.close)
        app.state.applications = self.service
        self.addCleanup(setattr,app.state,"applications",None)
        self.owner,self.other,self.student,self.admin = self.d.users.keys()
        self.addCleanup(self.cleanup_data)

    def cleanup_data(self):
        with self.factory.begin() as c:
            ids = select(Application.application_id).where(Application.room_id==self.prefix)
            for model in (ApprovalTask, ApplicationEvent, Outbox, SubmissionKey):
                c.execute(delete(model).where(model.application_id.in_(ids)))
            c.execute(delete(Application).where(Application.room_id==self.prefix))

    def call(self, verb, route, token=None, **params):
        return self.web.request(verb,"/api/m2/v1/"+route,headers={"Authorization":"Bearer "+(token or self.owner),
                                **params.pop("headers",{})},**params)

    def submit(self, token=None, key=None, hours=48, **updates):
        data = dict(roomId=self.prefix, title="活动", activityType="MEETING", attendeeCount=20,
                    startsAt=utc_text(self.now.replace(minute=0,second=0)+timedelta(hours=hours)), endsAt=utc_text(self.now.replace(minute=0,second=0)+timedelta(hours=hours+1)))
        return self.call("POST","applications",token,json=data|updates,headers={"Idempotency-Key":key or str(uuid4())})

    def test_M2_01_AC1_AC2_AC3_AC5_eligibility(self):
        self.assertEqual(self.call("GET","rooms",self.student).status_code,403)
        self.assertEqual(self.submit(self.student).status_code,403)
        self.assertEqual(len(self.call("GET","rooms?minCapacity=31").json()["items"]),0)
        self.d.room["departmentId"]="EE"
        self.assertEqual(self.submit().status_code,403)
        self.d.room["departmentId"]="CS"
        self.d.missing=True
        self.assertEqual(self.submit().json()["code"],"NO_APPROVER_AVAILABLE")
        self.assertFalse(self.d.calls)
        self.d.missing=False
        self.assertEqual(self.submit().status_code,201)

    def test_M2_01_AC1_identity_dependency_fails_closed(self):
        self.assertEqual(self.call("GET", "rooms", "expired").status_code, 401)
        self.d.identity_status = 403
        result = self.submit()
        self.assertEqual((result.status_code, result.json()["code"]), (503, "DEPENDENCY_UNAVAILABLE"))
        self.assertFalse(self.d.calls)

    def test_M2_03_AC3_revision_conflict_is_upstream_rejection(self):
        self.d.mode = 409
        self.d.conflict_code = "STALE_REVISION"
        result = self.submit()
        self.assertEqual((result.status_code, result.json()["code"]), (502, "UPSTREAM_REJECTED"))
        self.assertEqual(self.call("GET", "applications").json()["items"][0]["status"], "SUBMIT_FAILED")

    def test_M2_03_AC5_AC7_inconsistent_receipt_and_original_response(self):
        self.d.receipt_revision = 2
        first = self.submit(key="receipt")
        self.assertEqual(first.status_code, 202)
        self.now += timedelta(seconds=1)
        self.d.receipt_revision = None
        drain(self.service, active=True)
        replay = self.submit(key="receipt")
        self.assertEqual((replay.status_code, replay.json()), (202, first.json()))
        self.assertEqual(self.call("GET", "applications/" + first.json()["id"]).json()["status"], "PENDING_DEPT")

    def test_M2_02_AC1_opening_filters_use_shanghai_local_day(self):
        self.d.room.update(openHour=8, closeHour=18, weekdays=[0])
        def count(start, end):
            return len(self.call("GET", "rooms", params={"startsAt": start, "endsAt": end}).json()["items"])
        self.assertEqual(count("2027-01-04T00:00:00Z", "2027-01-04T10:00:00Z"), 1)
        self.assertEqual(count("2027-01-04T00:00:00Z", "2027-01-04T11:00:00Z"), 0)
        self.assertEqual(count("2027-01-05T00:00:00Z", "2027-01-05T01:00:00Z"), 0)
        self.assertEqual(self.call("GET", "rooms", params={"startsAt": "2027-01-04T00:00:00Z"}).status_code, 422)
        self.assertFalse(self.d.calls)

    def test_M2_01_AC4_pending_limit(self):
        for hour in range(48,53):
            self.assertEqual(self.submit(hours=hour).status_code,201)
        self.assertEqual(self.submit(hours=53).json()["code"],"TOO_MANY_PENDING")

    def test_M2_03_AC2_AC7_AC8_input_time_and_idempotency(self):
        self.assertEqual(self.submit(hours=23).json()["code"],"LEAD_TIME_TOO_SHORT")
        self.assertEqual(self.submit(status="APPROVED").status_code,422)
        self.assertEqual(self.submit(attendeeCount=31).status_code,422)
        self.assertEqual(self.submit(hours=721).json()["code"],"TOO_FAR_IN_ADVANCE")
        self.assertEqual(self.submit(title=" ").json()["code"], "VALIDATION_FAILED")
        self.d.room["weekdays"] = []
        self.assertEqual(self.submit().status_code, 503)
        self.assertEqual(self.call("GET", "rooms").status_code, 503)
        self.d.room["weekdays"]=[6]
        self.assertEqual(self.submit().status_code,422)
        self.d.room["weekdays"]=list(range(7))
        first=self.submit(key="retry",hours=24)
        self.assertEqual(first.status_code,201)
        self.assertEqual(first.json(),self.submit(key="retry",hours=24).json())
        self.assertEqual(self.submit(key="retry",title="变化").json()["code"],"IDEMPOTENCY_KEY_REUSED")
        self.assertEqual(len(self.d.calls),1)

    def test_M2_03_AC4_concurrent_overlap(self):
        gate=threading.Barrier(2)
        def attempt(token):
            gate.wait(timeout=5)
            return self.submit(token)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses=list(pool.map(attempt,[self.owner,self.other]))
        self.assertEqual(sorted(r.status_code for r in responses),[201,409])
        self.assertEqual(next(r for r in responses if r.status_code==409).json()["code"],"ROOM_ALREADY_REQUESTED")
        self.assertEqual(len(self.d.calls),1)

    def test_M2_03_AC3_conflict_and_permanent_rejection(self):
        self.d.mode=409
        self.assertEqual(self.submit(key="occupied").json()["code"],"ROOM_HAS_PERSONAL_RESERVATIONS")
        self.assertEqual(self.submit(key="occupied").status_code,409)
        self.assertEqual(self.call("GET","applications").json()["items"][0]["status"],"CONFLICT")
        self.d.mode=403
        self.assertEqual(self.submit().status_code,502)
        self.assertEqual(self.d.calls[-1]["revision"],1)

    def test_M2_03_AC5_AC6_retry_and_compensation(self):
        self.d.mode=503
        waiting=self.submit(key="uncertain")
        self.assertEqual(waiting.status_code,202)
        uid=waiting.json()["id"]
        for seconds in BACKOFF:
            self.now+=timedelta(seconds=seconds)
            drain(self.service,active=True)
        self.assertEqual(len(self.d.calls),6)
        self.assertTrue(all(p==self.d.calls[0] for p in self.d.calls))
        self.assertEqual(self.call("GET","applications/"+uid).json()["status"],"SUBMIT_FAILED")
        self.d.mode=200
        drain(self.service,active=False)
        self.assertEqual(self.d.calls[-1]["revision"],2)
        self.assertEqual(self.call("GET","applications/"+uid).json()["m1Sync"],"RELEASED")
        self.d.mode=503
        uid=self.submit().json()["id"]
        self.now+=timedelta(seconds=1)
        self.d.mode=200
        drain(self.service,active=True)
        self.assertEqual(self.call("GET","applications/"+uid).json()["status"],"PENDING_DEPT")

    def test_M2_06_AC1_AC2_AC3_M2_09_owner_and_optimistic_version(self):
        a=self.submit().json()
        route="applications/"+a["id"]
        self.assertEqual(self.call("GET",route,self.other).status_code,404)
        self.assertEqual(self.call("GET","applications",self.other).json()["total"],0)
        self.assertEqual(self.call("GET",route).json()["allowedActions"],["withdraw"])
        self.assertEqual(self.call("POST",route+"/withdraw",self.other,json={"version":a["version"]}).status_code,403)
        self.assertEqual(self.call("POST",route+"/withdraw",json={"version":1}).status_code,409)
        self.assertEqual(self.call("POST",route+"/withdraw",json={"version":a["version"]}).json()["status"],"WITHDRAWN")
        with self.factory.begin() as c:
            task=c.scalars(select(ApprovalTask).where(ApprovalTask.application_id==UUID(a["id"]))).one()
            self.assertEqual(task.status,"CLOSED")
        self.assertEqual([e["label"] for e in self.call("GET",route).json()["timeline"]], ["提交申请","教室已预占","撤回申请"])
        b=self.submit().json()
        with self.factory.begin() as c:
            c.get(Application,UUID(b["id"])).status="APPROVED"
        self.assertEqual(self.call("POST","applications/"+b["id"]+"/withdraw",json={"version":b["version"]}).status_code,409)

    def test_M2_11_AC1_AC2_release_retry_same_payload_and_notifications(self):
        a=self.submit().json();route="applications/"+a["id"]
        self.call("POST",route+"/withdraw",json={"version":a["version"]})
        self.d.mode=503
        drain(self.service,active=False)
        for seconds in BACKOFF:
            self.now+=timedelta(seconds=seconds)
            drain(self.service,active=False)
        self.assertEqual(self.call("GET",route).json()["m1Sync"],"RELEASE_FAILED")
        categories={e.get("category") for e in self.d.events}
        self.assertTrue({"M2_SUBMITTED","M2_TASK_ASSIGNED","M2_SYNC_FAILED"} <= categories)
        self.assertEqual(self.call("POST",route+"/retry-sync").status_code,403)
        notice = next(e for e in self.d.events if e.get("category") == "M2_SYNC_FAILED")
        self.assertEqual(notice["link"], "/m2/" + route + "/retry-sync")
        self.assertEqual(self.call("GET", route, self.admin).status_code, 404)
        receipt = self.call("POST", route + "/retry-sync", self.admin)
        self.assertEqual((receipt.status_code, receipt.json()), (202, {"id": a["id"], "m1Sync": "RELEASING"}))
        self.d.mode=200
        drain(self.service,active=False)
        self.assertEqual(self.call("GET",route).json()["m1Sync"],"RELEASED")
        self.assertTrue(all(p==self.d.calls[1] for p in self.d.calls[1:]))
