"""M2 resource delivery and approval expiry worker."""
import logging
import os
import time

from services.platform import utcnow
from services.m2 import approvals
from services.m2.runtime import configured
from services.m2.delivery import drain


def retry_submitting(service):
    drain(service, active=True)


def dispatch_outbox(service):
    drain(service, active=False)


def main():
    interval = int(os.getenv("M2_WORKER_INTERVAL_SECONDS", "60"))
    if interval < 1:
        raise ValueError("M2_WORKER_INTERVAL_SECONDS must be positive")
    with configured() as service:
        while True:
            for job, argument in ((retry_submitting, service), (dispatch_outbox, service),
                                  (approvals.expire_due_tasks, utcnow())):
                try:
                    job(argument)
                except Exception as error:
                    logging.error("M2 worker %s failed (%s)", job.__name__, type(error).__name__)
            time.sleep(interval)


if __name__ == "__main__":
    main()
