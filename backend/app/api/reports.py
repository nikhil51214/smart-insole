from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import public_error
from app.database.session import SessionLocal, get_db
from app.models import Experiment, Report
from app.reports.pdf import build_report
from app.schemas.api import ReportRequest
from app.services import pipeline, signals
from app.services.comparison import experiment_metrics, score
from app.services.summaries import latest_anomaly, latest_compensation, latest_drift, primary_dataset
from app.signal_processing.filters import apply_pipeline

router = APIRouter(prefix="/reports", tags=["reports"])


def _out(r: Report) -> dict:
    return {"id": r.id, "title": r.title, "experiment_ids": r.experiment_ids, "sections": r.sections, "status": r.status,
            "error": r.error, "created_at": r.created_at.isoformat(), "download_ready": r.status == "done"}


def _generate(report_id: str) -> None:
    db = SessionLocal()
    rep = db.get(Report, report_id)
    try:
        rep.status = "running"
        db.commit()
        items, comp_inputs = [], []
        for eid in rep.experiment_ids:
            exp = db.get(Experiment, eid)
            if not exp:
                continue
            ds = primary_dataset(exp)
            it = {"exp": exp, "ds": ds, "fs": None, "rows": []}
            if ds and ds.status == "ready":
                fs = pipeline.latest_feature_set(db, ds.id)
                it["fs"] = fs
                if fs:
                    it["rows"] = pipeline.feature_rows(fs)
                    it["ar"] = latest_anomaly(db, fs)
                    it["dm"] = latest_drift(db, fs)
                    it["cr"] = latest_compensation(db, it["dm"]) if it["dm"] else None
                    sig = signals.get_signal(ds)
                    y, _ = apply_pipeline(sig.v, sig.fs, fs.params.get("preprocessing_steps") or [])
                    it["signal"] = (sig.t, sig.v, y)
                    if fs.n_taps >= 20:
                        comp_inputs.append({"experiment_id": exp.id, "name": exp.name, "composition_wt_pct": exp.composition_wt_pct,
                                            "metrics": experiment_metrics(it["rows"], it["dm"].analysis if it["dm"] else None,
                                                                          it["ar"].report.get("anomaly_fraction") if it["ar"] else None,
                                                                          (fs.summary or {}).get("spectral"))})
            items.append(it)
        comparison = score(comp_inputs) if len(comp_inputs) >= 2 else None
        path = get_settings().report_dir / f"report_{rep.id}.pdf"
        build_report(str(path), rep.title, rep.sections, items, comparison)
        rep.file_path, rep.status = str(path), "done"
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        rep = db.get(Report, report_id)
        rep.status, rep.error = "failed", public_error(exc, f"report {report_id}")
        db.commit()
    finally:
        db.close()


@router.post("", status_code=202)
def create_report(body: ReportRequest, background: BackgroundTasks, db: Session = Depends(get_db)):
    missing = [i for i in body.experiment_ids if not db.get(Experiment, i)]
    if missing:
        raise HTTPException(404, f"Unknown experiment(s): {missing}")
    rep = Report(title=body.title, experiment_ids=body.experiment_ids, sections=list(body.sections))
    db.add(rep)
    db.commit()
    background.add_task(_generate, rep.id)
    return _out(rep)


@router.get("")
def list_reports(db: Session = Depends(get_db)):
    return [_out(r) for r in db.scalars(select(Report).order_by(Report.created_at.desc())).all()]


@router.get("/{report_id}")
def get_report(report_id: str, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found.")
    return _out(r)


@router.get("/{report_id}/download")
def download_report(report_id: str, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r or r.status != "done" or not r.file_path or not Path(r.file_path).exists():
        raise HTTPException(404, "Report file is not available.")
    return FileResponse(r.file_path, media_type="application/pdf", filename=f"{r.title[:60].replace(' ', '_')}.pdf")


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: str, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found.")
    if r.file_path:
        Path(r.file_path).unlink(missing_ok=True)
    db.delete(r)
    db.commit()
