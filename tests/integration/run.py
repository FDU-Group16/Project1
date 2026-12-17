"""Run the P0 integration cases in one disposable deployment, serially."""
import argparse
import re
import signal
import sys
import traceback
from uuid import uuid4

from client import Client, Failure, check, request
from identity import test_IT_10, test_IT_12
from recovery import test_IT_05, test_IT_08
from reminders import test_IT_11
from repairs import test_IT_01, test_IT_02, test_IT_03
from rooms import test_IT_04, test_IT_06, test_IT_07
from stack import disposable


def test_IT_09(ctx):  # X-03
    """Only this scenario uses the internal writeback API, on an isolated loopback port."""
    room = ctx.room("H2-301")["id"]
    slot = ctx.slot(2, 10)
    seats = ctx.seats(room, slot)
    check(seats, "幂等测试前应有可约座位")
    # Docker may assign a new random host port when IT-08 restarts m1-api.
    endpoint = ctx.stack.endpoint("m1-api", 3101)
    active = dict(roomId=room, revision=1, status="ACTIVE", **slot)
    released = dict(active, revision=2, status="RELEASED")

    def write(uid, body, status=200):
        result = request(endpoint + "/internal/v1/room-blocks/m2/" + uid, "PUT", status,
                         headers={"Authorization": "Bearer " + ctx.stack.env["M1_M2_TOKEN"]},
                         json_body=body)
        if status == 409:
            check(result["code"] == "STALE_REVISION", "旧版本应报告 STALE_REVISION")
        else:
            check(result["sourceId"] == uid and all(result[k] == v for k, v in body.items()),
                  "写回回执与请求不符")
        return result

    uid = str(uuid4())
    first = write(uid, active)
    for _ in range(2):
        check(write(uid, active) == first, "同一版本重复写回改变了回执")
    check(not ctx.seats(room, slot) and len(ctx.provenance(room, "M2", uid)) == 1, "重复预占未幂等")
    write(uid, released)
    write(uid, active, 409)
    check(ctx.seats(room, slot) == seats and len(ctx.provenance(room, "M2", uid)) == 2, "旧预占覆盖了已释放版本")

    late = str(uuid4())
    write(late, released)
    write(late, active, 409)
    events = ctx.provenance(room, "M2", late)
    check(ctx.seats(room, slot) == seats and [e["action"] for e in events] == ["RELEASED"],
          "乱序写回使预占复活")


CASES = (test_IT_01, test_IT_02, test_IT_04, test_IT_05, test_IT_06, test_IT_03, test_IT_07,
         test_IT_08, test_IT_09, test_IT_10, test_IT_11, test_IT_12)


def run(ctx):
    failed = 0
    for test in CASES:
        case = test.__name__[len("test_"):].replace("_", "-")
        try:
            test(ctx)
        except Exception as error:
            failed += 1
            # Driver errors can include passwords/tokens. Emit a source location, never their raw text.
            frame = traceback.extract_tb(error.__traceback__)[-1]
            detail = str(error) if isinstance(error, Failure) else type(error).__name__
            print(f"FAIL {case} {detail} ({frame.name} L{frame.lineno})", flush=True)
        else:
            print(f"PASS {case}", flush=True)
    print(f"通过 {len(CASES) - failed}/{len(CASES)}，失败 {failed}", flush=True)
    return int(failed > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-sha", help="Use the existing staging images of this exact commit")
    args = parser.parse_args()
    if args.release_sha and not re.fullmatch("[0-9a-f]{40}", args.release_sha):
        parser.error("expected a full commit SHA")
    with disposable(args.release_sha) as stack:
        return run(Client(stack))


def interrupt(*args):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGHUP, interrupt)
    try:
        sys.exit(main())
    except Failure as error:
        sys.exit(str(error))
