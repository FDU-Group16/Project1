"""Synthetic actors and rooms injected by M3 tests."""
from services.m3.ports import Actor

IDENTITIES = [
    ("demo-reporter", Actor("reporter-1", "同学一", "reporter", frozenset({"repair:report"}))),
    ("demo-reporter-2", Actor("reporter-2", "同学二", "reporter", frozenset({"repair:report"}))),
    ("demo-admin", Actor("admin-1", "物业管理员", "admin", frozenset({"repair:dispatch", "repair:report"}))),
    ("demo-technician", Actor("technician-1", "维修员一", "technician", frozenset({"repair:work", "repair:report"}))),
    ("demo-technician-2", Actor("technician-2", "维修员二", "technician", frozenset({"repair:work", "repair:report"}))),
    # Same stable IDs as the shared Web development session. These public
    # fixtures remain local to M3 and confer no rights in real D or M1.
    ("dev-student-cs", Actor("dev-student-cs", "计算机学院学生", "reporter",
                             frozenset({"repair:report", "seat:reserve"}), "cs")),
    ("dev-student-ee", Actor("dev-student-ee", "电子学院学生", "reporter",
                             frozenset({"repair:report", "seat:reserve"}), "ee")),
    ("dev-repair-admin", Actor("dev-repair-admin", "维修管理员", "admin",
                               frozenset({"repair:dispatch", "repair:report"}))),
    ("dev-technician-1", Actor("dev-technician-1", "维修员一", "technician",
                               frozenset({"repair:work", "repair:report"}))),
    ("dev-technician-2", Actor("dev-technician-2", "维修员二", "technician",
                               frozenset({"repair:work", "repair:report"}))),
]


class FixtureDirectory:
    def authenticate(self, token):
        return next((actor for key, actor in IDENTITIES if key == token), None)

    def rooms(self, actor):
        return [{"id": "room-101", "name": "第一教学楼 101 自习室"},
                {"id": "room-202", "name": "第二教学楼 202 自习室"}]

    def technicians(self, actor):
        return [a for _, a in IDENTITIES if a.role == "technician"]
