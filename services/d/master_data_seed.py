"""D-02 演示房间与座位，归 M1-A 维护。"""

# Code, name, building, floor, type, department, capacity, seat count,
# fixed sockets, rail sockets, individual booking, whole room, close hour,
# weekdays, facilities. The specified venue usage and hours follow §6.5.
FULL_WEEK = [0, 1, 2, 3, 4, 5, 6]
WORK_WEEK = [0, 1, 2, 3, 4]
DEMO_ROOMS = (
    ("H3-101", "三教 101 公共自习室", "三教", 1, "STUDY_ROOM", None, 40, 40, 10, 6, True, False, 22, FULL_WEEK, []),
    ("H3-205", "三教 205 计算机学院自习室", "三教", 2, "STUDY_ROOM", "CS", 24, 24, 12, 0, True, False, 22, WORK_WEEK, []),
    ("H2-301", "二教 301 多媒体教室", "二教", 3, "CLASSROOM", None, 60, 30, 30, 0, True, True, 22, FULL_WEEK, ["PROJECTOR"]),
    ("LIB-4F", "图书馆四楼静音区", "图书馆", 4, "STUDY_ROOM", None, 60, 60, 0, 20, True, False, 23, FULL_WEEK, []),
    ("H6-110", "六教 110 报告厅", "六教", 1, "LECTURE_HALL", None, 200, 0, 0, 0, False, True, 21, FULL_WEEK, []),
    ("H2-302", "二教 302 研讨室", "二教", 3, "CLASSROOM", "EE", 20, 12, 0, 0, False, True, 22, WORK_WEEK, []),
)


def seed_rooms(conn, profile: str) -> None:
    if profile != "demo":
        return

    for (code, name, building, floor, room_type, department, capacity, seats, fixed, rail,
         seat_reservable, room_reservable, close_hour, weekdays, facilities) in DEMO_ROOMS:
        conn.execute("""INSERT INTO rooms (
            id,code,name,building,floor,room_type,department_id,capacity,seat_reservable,
            room_reservable,open_hour,close_hour,weekdays,facilities)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,8,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (f"demo-{code}", code, name, building, floor, room_type, department, capacity,
             seat_reservable, room_reservable, close_hour, weekdays, facilities))
        room = conn.execute("SELECT id,retired FROM rooms WHERE code=%s", (code,)).fetchone()
        if room is None or room["id"] != f"demo-{code}" or room["retired"]:
            continue
        for number in range(1, seats + 1):
            seat_number = f"A-{number:02d}"
            socket_type = "FIXED" if number <= fixed else "RAIL" if number <= fixed + rail else "NONE"
            conn.execute("""INSERT INTO seats(id,room_id,number,socket_type)
                VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (f"{room['id']}-{seat_number}", room["id"], seat_number, socket_type))
