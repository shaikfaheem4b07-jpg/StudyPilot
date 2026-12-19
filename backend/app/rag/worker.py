"""Separate worker process for queued document jobs.

Run with:  python -m app.rag.worker
Requires JOB_RUNNER=external on the API so uploads stay queued.
"""
from __future__ import annotations

import logging
import time
import uuid

from sqlalchemy.orm import Session

from app.config import Settings
from app.db import make_engine
from app.rag.jobs import claim_next_job, run_claimed_job


def run_once(engine, settings: Settings, worker_id: str) -> bool:
    """Claim and run at most one job. Returns True when a job was processed."""
    with Session(engine) as db:
        job_id = claim_next_job(db, worker_id)
    if job_id is None:
        return False
    run_claimed_job(engine, settings, job_id)
    return True


def main() -> int:
    settings = Settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
    engine = make_engine(settings.database_url)
    worker_id = f"worker-{uuid.uuid4().hex[:10]}"
    try:
        while True:
            processed = run_once(engine, settings, worker_id)
            if not processed:
                time.sleep(settings.worker_poll_seconds)
    except KeyboardInterrupt:
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
