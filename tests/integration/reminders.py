"""X / IT-11. Run serially in a fresh demo stack: process_due scans all reservations."""
from datetime import datetime, timedelta
from urllib.parse import quote

from client import check, eventually


STUDENT = "stu-cs-01"
RESERVATIONS = "/api/v1/reservations"
TITLE = "预约即将开始"

# Use the existing worker entry points, without changing the HTTP clock or the
# running scheduler's heartbeat. The actual D-03 API and SMTP service stay live.
_ROUND = """
import sys
from datetime import datetime
from services.m1.scheduler import process_due, flush_outbox

at = datetime.fromisoformat(sys.argv[1])
if process_due(at):
    raise SystemExit("unexpected no-show during IT-11")
result = flush_outbox(at)
if result["simulated"] or result["failed"]:
    raise SystemExit("IT-11 requires successful real outbox delivery")
"""


def _run_workers(ctx, at):
    ctx.exec_in("m1-scheduler", "python", "-c", _ROUND, at.isoformat())
    ctx.exec_in("d-worker", "python", "-m", "services.d.worker", "--once")


def _notices(ctx, uid, category="M1_REMINDER_BEFORE_START"):
    matches = []
    offset = 0
    while True:
        page = ctx.call("d", "GET", "/api/v1/notifications", STUDENT,
                        params={"offset": offset, "limit": 100})
        matches.extend(row for row in page["items"] if row["sourceSystem"] == "M1"
                       and row["sourceRef"] == uid and row["category"] == category)
        offset += len(page["items"])
        if offset >= page["total"]:
            return matches
        check(page["items"], "站内信分页未返回预期记录")


def _emails(ctx, link, title=TITLE):
    matches = []
    start = 0
    while True:
        page = ctx.mailpit("/messages", params={"start": start, "limit": 100})
        for summary in page["messages"]:
            if summary["Subject"] == title:
                mail = ctx.mailpit("/message/" + quote(summary["ID"], safe=""))
                if link in mail["Text"]:
                    matches.append(mail)
        start += len(page["messages"])
        if start >= page["total"]:
            return matches
        check(page["messages"], "Mailpit 分页未返回预期记录")


def test_IT_11(ctx):  # X-05 M1-09-AC6
    """Verify both sides of the T−15 minute boundary and replay the same instant."""
    room_id = ctx.room("H3-101")["id"]
    slot = ctx.slot(1, 9, 1)
    seats = ctx.seats(room_id, slot)
    check(seats, "IT-11 明日 09:00 应有可约座位")
    booking = ctx.call("m1", "POST", RESERVATIONS, STUDENT,
                       json=dict(roomId=room_id, seatId=seats[0], **slot))
    uid = booking["id"]
    link = f"/m1/reservations/{uid}"
    check(booking["status"] == "RESERVED" and booking["userId"] == ctx.user(STUDENT)["id"]
          and booking["startsAt"] == slot["startsAt"], "IT-11 未按计划创建本人预约")
    due = datetime.fromisoformat(slot["startsAt"].replace("Z", "+00:00")) - timedelta(minutes=15)
    _run_workers(ctx, due - timedelta(seconds=1))
    check(not _notices(ctx, uid) and not _emails(ctx, link), "预约开始前 15 分 1 秒不应提醒")
    _run_workers(ctx, due)
    notices = eventually(lambda: _notices(ctx, uid), "等待预约开始前提醒站内信")
    check(len(notices) == 1, "同一预约应恰有一条开始前提醒站内信")
    notice = notices[0]
    check(notice["link"] == link and notice["title"] == TITLE
          and all(text in notice["body"] for text in (booking["roomName"], booking["seatNumber"], "09:00")),
          "站内信应含预约链接、教室、座位与北京时间")
    emails = eventually(lambda: _emails(ctx, link), "等待预约开始前提醒投递至 Mailpit")
    check(len(emails) == 1, "同一预约应恰有一封开始前提醒邮件")
    email = emails[0]
    check([to["Address"] for to in email["To"]] == [f"{STUDENT}@example.edu"]
          and notice["body"] in email["Text"], "提醒邮件应发给预约人并与站内信内容一致")
    _run_workers(ctx, due)
    check([n["id"] for n in _notices(ctx, uid)] == [notice["id"]], "重复调度改变了站内信记录")
    check([m["ID"] for m in _emails(ctx, link)] == [email["ID"]], "重复调度改变了 Mailpit 邮件记录")

    # M1-09-AC6 also references IT-11. D is unreachable at the exact check-in deadline.
    deadline = due + timedelta(minutes=30)
    with ctx.outage("d-api"):
        ctx.exec_in("m1-scheduler", "python", "-c", """
from datetime import datetime
import sys
from services.m1.scheduler import process_due, flush_outbox
at = datetime.fromisoformat(sys.argv[1])
if process_due(at) != 1 or not flush_outbox(at)["failed"]:
    raise SystemExit("expected one no-show and a failed delivery")
""", deadline.isoformat())
    current = ctx.call("m1", "GET", f"{RESERVATIONS}/{uid}", STUDENT)
    check(current["status"] == "NO_SHOW", "D 中断时未按时完成未签到处理")
    category = "M1_NO_SHOW"
    check(not _notices(ctx, uid, category), "重试前不应出现未签到通知")
    for _ in range(2):
        _run_workers(ctx, deadline + timedelta(seconds=1))
    notices = eventually(lambda: _notices(ctx, uid, category), "等待未签到站内信补发")
    check(len(notices) == 1, "未签到通知应恰好补发一次")
    emails = eventually(lambda: _emails(ctx, link, notices[0]["title"]), "等待未签到邮件补发")
    check(len(emails) == 1, "未签到邮件重复补发")
    ctx.audit(uid, "m1.reservation.create", "m1.reservation.no_show")
