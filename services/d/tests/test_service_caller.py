"""M1A-1 acceptance for the shared service-token validator."""

import os
import unittest
from unittest.mock import patch

from fastapi import Request

from services.platform import Problem, require_service_caller


class ServiceCallerTests(unittest.TestCase):
    def caller(self, authorization: bytes | None) -> str:
        headers = [] if authorization is None else [(b"authorization", authorization)]
        request = Request({"type": "http", "headers": headers})
        return require_service_caller(request, "D", ("M1", "M2", "M3"))

    def test_M1A_1_service_caller_returns_matching_configured_caller(self):
        with patch.dict(os.environ, {"D_M1_TOKEN": "m1-test-token", "D_M2_TOKEN": "m2-test-token"}, clear=True):
            self.assertEqual(self.caller(b"Bearer m2-test-token"), "M2")

    def test_M1A_1_service_caller_rejects_wrong_or_disallowed_token(self):
        with patch.dict(os.environ, {"D_M1_TOKEN": "m1-test-token", "D_OTHER_TOKEN": "outside-test-token"}, clear=True):
            for header in (b"Bearer wrong-test-token", b"Bearer m1-test-tokenX", b"Bearer outside-test-token", b"Basic m1-test-token"):
                with self.subTest(header=header), self.assertRaises(Problem) as caught:
                    self.caller(header)
                self.assertEqual((caught.exception.status, caught.exception.code), (401, "SERVICE_TOKEN_INVALID"))

    def test_M1A_1_service_caller_rejects_missing_token(self):
        with patch.dict(os.environ, {"D_M1_TOKEN": "m1-test-token"}, clear=True):
            for header in (None, b"Bearer "):
                with self.subTest(header=header), self.assertRaises(Problem) as caught:
                    self.caller(header)
                self.assertEqual((caught.exception.status, caught.exception.code), (401, "SERVICE_TOKEN_INVALID"))

    def test_M1A_1_service_caller_reports_missing_configuration(self):
        with patch.dict(os.environ, {"D_M2_TOKEN": "", "M1_M2_TOKEN": "other-callee-token"}, clear=True):
            with self.assertRaises(Problem) as caught:
                self.caller(b"Bearer other-callee-token")
            self.assertEqual((caught.exception.status, caught.exception.code), (503, "SERVICE_TOKEN_NOT_CONFIGURED"))
