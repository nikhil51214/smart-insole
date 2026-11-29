"""Background processing jobs with persisted status (survives restarts; interrupted jobs are marked failed)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import update

from app.core.errors import public_error
from app.database.session import SessionLocal
from app.models import ProcessingJob
from app.utils.jsonsafe import clean

log = logging.getLogger(__name__)


def create_job(db, job_type: str, experiment_id: str | None = None, dataset_id: str | None = None, params: dict | None = None) -> ProcessingJob:
    job = ProcessingJob(job_type=job_type, experiment_id=experiment_id, dataset_id=dataset_id, params=clean(params or {}))
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def run_job(job_id: str, fn) -> None:
    """Execute fn(db, job, progress) in its own session, recording status, progress and errors."""
    db = SessionLocal()
    try:
        job = db.get(ProcessingJob, job_id)
        job.status, job.started_at, job.progress = "running", datetime.now(timezone.utc), 0.02
        db.commit()

        def progress(frac: float, msg: str):
            job.progress, job.message = float(frac), msg
            db.commit()

        result = fn(db, job, progress)
        job.status, job.progress, job.result, job.message = "done", 1.0, clean(result or {}), "Completed"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        log.exception("Job %s failed", job_id)
        job = db.get(ProcessingJob, job_id)
        if job:
            # Expected analysis problems (ValueError and its subclasses) carry a message meant for the user. Anything
            # else is a bug: log it in full and show only a reference, plus detail outside production.
            job.error = public_error(exc, f"job {job_id}")
            job.status, job.message = "failed", "Failed"
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


def mark_interrupted_jobs() -> None:
    db = SessionLocal()
    try:
        db.execute(update(ProcessingJob).where(ProcessingJob.status.in_(["queued", "running"]))
                   .values(status="failed", error="Interrupted by a server restart.", finished_at=datetime.now(timezone.utc)))
        db.commit()
    finally:
        db.close()
