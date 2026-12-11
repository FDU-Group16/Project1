"""Verify M1-03-AC5 fails when the quota comparison allows one extra booking."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[3]
    test = 'services.m1.tests.test_behavior.M1Behavior.test_M1_03_AC5_upcoming_quota_and_cancel'
    command = [sys.executable, "-m", "unittest", test]
    subprocess.run(command, cwd=root, check=True)
    with tempfile.TemporaryDirectory(prefix="m1-quota-mutation-") as temp:
        sandbox = Path(temp)
        shutil.copytree(root / "services", sandbox / "services",
                        ignore=shutil.ignore_patterns("__pycache__"))
        source = sandbox / "services/m1/reservations.py"
        original = source.read_text()
        anchor = "if upcoming >= limit:"
        if original.count(anchor) != 1:
            raise AssertionError("Quota mutation must match exactly one comparison")
        source.write_text(original.replace(anchor, "if upcoming > limit:"))
        env = {**os.environ, "PYTHONPATH": str(sandbox)}
        result = subprocess.run(command, cwd=sandbox, env=env, capture_output=True, text=True)
        if result.returncode != 1 or "AssertionError: 200 != 409" not in result.stderr:
            raise AssertionError(f"Quota mutation did not fail with the expected assertion: {result.stderr}")
    subprocess.run(command, cwd=root, check=True)
    print("PASS mutation: >= to > fails M1-03-AC5, and the unmodified implementation passes.")


if __name__ == "__main__":
    main()
