"""M2 resource delivery and approval expiry worker."""
import logging
import os
import time

from services.platform import utcnow
from services.m2 import approvals


def retry_submitting(now):
    """M2A-2 handles pending ACTIVE receipts."""


def dispatch_outbox(now):
    """M2A-2 delivers due outbox rows."""


def main():
    interval = int(os.getenv("M2_WORKER_INTERVAL_SECONDS", "60"))
    if interval < 1:
        raise ValueError("M2_WORKER_INTERVAL_SECONDS must be positive")
    while True:
        for job in (retry_submitting, dispatch_outbox, approvals.expire_due_tasks):
            try:
                job(utcnow())
            except Exception as error:
                logging.error("M2 worker %s failed (%s)", job.__name__, type(error).__name__)
        time.sleep(interval)


if __name__ == "__main__":
    main()
