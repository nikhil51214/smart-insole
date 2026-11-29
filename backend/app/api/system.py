"""Health, jobs and settings."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models import AppSetting, ProcessingJob
from app.schemas.api import (AnomalyRequest, CompensationRequest, DriftRequest, FilterStep, JobOut, SettingsIn,
                             TapParams)
from app.services.pipeline import DEFAULT_SETTINGS, get_app_settings
from app.utils.jsonsafe import clean

router = APIRouter(tags=["system"])

# Each stored settings section is validated with the same model the analysis endpoints use, so a bad value is
# rejected when it is saved rather than breaking every later analysis.
_SECTION_MODELS = {"tap_detection": TapParams, "anomaly": AnomalyRequest, "drift": DriftRequest,
                   "compensation": CompensationRequest}
_EXTRA_KEYS = {"tap_detection": {"accept_false_rate"}}
_STEPS = TypeAdapter(list[FilterStep])


def _validation_message(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5])


def _validate_settings(current: dict, incoming: dict) -> None:
    for key, value in incoming.items():
        if key in _SECTION_MODELS:
            if not isinstance(value, dict):
                raise HTTPException(422, f"{key} must be an object.")
            model = _SECTION_MODELS[key]
            unknown = set(value) - set(model.model_fields) - _EXTRA_KEYS.get(key, set())
            if unknown:
                raise HTTPException(422, f"Unknown {key} settings: {sorted(unknown)}")
            if "accept_false_rate" in value:
                afr = value["accept_false_rate"]
                if not isinstance(afr, (int, float)) or not 0 < afr < 0.5:
                    raise HTTPException(422, "tap_detection.accept_false_rate must be a number between 0 and 0.5.")
            merged = {**(current.get(key) or {}), **value}
            merged.pop("accept_false_rate", None)
            try:
                model.model_validate(merged)
            except ValidationError as exc:
                raise HTTPException(422, f"Invalid {key} settings: {_validation_message(exc)}") from exc
        elif key == "preprocessing":
            if not isinstance(value, list) or len(value) > 20:
                raise HTTPException(422, "preprocessing must be a list of at most 20 filter steps.")
            try:
                _STEPS.validate_python(value)
            except ValidationError as exc:
                raise HTTPException(422, f"Invalid preprocessing steps: {_validation_message(exc)}") from exc


@router.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    s = get_settings()
    body = {"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "unreachable",
            "environment": s.environment, "max_upload_mb": s.max_upload_mb}
    # 503 lets load balancers and monitors see that the API cannot serve data; /health stays a pure liveness check.
    return body if db_ok else JSONResponse(status_code=503, content=body)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    return job


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(db: Session = Depends(get_db), experiment_id: str | None = None, limit: int = Query(50, ge=1, le=500)):
    q = select(ProcessingJob).order_by(ProcessingJob.created_at.desc()).limit(min(limit, 200))
    if experiment_id:
        q = q.where(ProcessingJob.experiment_id == experiment_id)
    return db.scalars(q).all()


@router.get("/settings")
def read_settings(db: Session = Depends(get_db)):
    return {"values": get_app_settings(db), "defaults": DEFAULT_SETTINGS}


@router.put("/settings")
def write_settings(body: SettingsIn, db: Session = Depends(get_db)):
    allowed = set(DEFAULT_SETTINGS)
    bad = [k for k in body.values if k not in allowed]
    if bad:
        raise HTTPException(422, f"Unknown settings: {bad}")
    mains = body.values.get("mains_frequency_hz")
    if mains is not None and (isinstance(mains, bool) or mains not in (50, 60, 50.0, 60.0)):
        raise HTTPException(422, "Mains frequency must be 50 or 60 Hz.")
    _validate_settings(get_app_settings(db), body.values)
    row = db.get(AppSetting, "defaults")
    if row is None:
        row = AppSetting(key="defaults", value={})
        db.add(row)
    merged = dict(row.value or {})
    merged.update(clean(body.values))
    row.value = merged
    db.commit()
    return {"values": get_app_settings(db)}


@router.delete("/settings")
def reset_settings(db: Session = Depends(get_db)):
    row = db.get(AppSetting, "defaults")
    if row:
        db.delete(row)
        db.commit()
    return {"values": get_app_settings(db)}
