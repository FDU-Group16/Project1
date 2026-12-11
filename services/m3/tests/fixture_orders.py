"""Idempotent synthetic work orders for isolated tests."""
from .fixture_directory import FixtureDirectory


def seed(service):
    if service.settings.mode != "test" or not isinstance(service.directory, FixtureDirectory):
        raise ValueError("Synthetic seeds require a test fixture directory")
    reporter = service.directory.authenticate("demo-reporter")
    fixtures = [
        ("lamp", {"roomId": "room-101", "category": "electrical", "title": "靠窗阅读灯不亮",
                  "description": "开发演示数据：第一排靠窗阅读灯无法点亮，请检查。"}),
        ("chair", {"roomId": "room-202", "category": "facilities", "title": "座椅靠背松动",
                   "description": "开发演示数据：第二排座椅靠背松动，请安排检修。"}),
    ]
    return [service.create(reporter, payload, f"m3-development-seed-v1:{key}")
            for key, payload in fixtures]
