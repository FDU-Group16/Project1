"""services.platform.require_service_caller 的行为测试（D-01-09；D-03、D-04 内部接口依赖它）。"""

import os
import unittest
from unittest.mock import patch

from starlette.requests import Request

from services.platform import Problem, require_service_caller

TOKENS = {"D_M1_TOKEN": "caller-test-m1-credential", "D_M2_TOKEN": "caller-test-m2-credential"}  # synthetic test-only values


def request_with(authorization: str | None) -> Request:
    headers = [] if authorization is None else [(b"authorization", authorization.encode())]
    return Request({"type": "http", "headers": headers})


class ServiceCallerTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, TOKENS)
        self.environment.start()
        os.environ.pop("D_M3_TOKEN", None)

    def tearDown(self):
        self.environment.stop()

    def test_D_01_09_matching_token_returns_caller(self):
        caller = require_service_caller(request_with("Bearer caller-test-m2-credential"), "D", ("M1", "M2", "M3"))
        self.assertEqual(caller, "M2")

    def test_D_01_09_wrong_or_user_token_is_401(self):
        for header in ("Bearer not-a-service-token", "Bearer caller-test-m2-credentialX", "Basic abc"):
            with self.assertRaises(Problem) as raised:
                require_service_caller(request_with(header), "D", ("M1", "M2", "M3"))
            self.assertEqual((raised.exception.status, raised.exception.code), (401, "SERVICE_TOKEN_INVALID"))

    def test_D_01_09_missing_header_is_401(self):
        with self.assertRaises(Problem) as raised:
            require_service_caller(request_with(None), "D", ("M1", "M2"))
        self.assertEqual(raised.exception.status, 401)

    def test_D_01_09_token_of_caller_outside_allowed_list_is_rejected(self):
        with self.assertRaises(Problem) as raised:
            require_service_caller(request_with("Bearer caller-test-m2-credential"), "D", ("M1",))
        self.assertEqual(raised.exception.status, 401)

    def test_D_01_09_unconfigured_is_503(self):
        with self.assertRaises(Problem) as raised:
            require_service_caller(request_with("Bearer anything"), "D", ("M3",))
        self.assertEqual((raised.exception.status, raised.exception.code), (503, "SERVICE_TOKEN_NOT_CONFIGURED"))


if __name__ == "__main__":
    unittest.main()
