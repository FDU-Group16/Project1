"""Strict check-chain entry: explicit private PostgreSQL, no skipped tests.

Run from repository root: python -m services.m2.tests.run_postgres.
Credentials use only M2_TEST_DATABASE_*; never DATABASE_URL or an implicit .env.
"""

from pathlib import Path
import sys
import unittest

from services.m2.db import test_database_url_from_env


def main() -> int:
    test_database_url_from_env()  # Validate explicit target before suite discovery.
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent))
    if suite.countTestCases() == 0:
        raise RuntimeError("No M2 behavior tests found")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped:
        print("M2 check rejected: failures, errors or skipped tests.", file=sys.stderr)
        return 1
    print(f"PASS M2 strict PostgreSQL check: {result.testsRun} tests, no skips.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
