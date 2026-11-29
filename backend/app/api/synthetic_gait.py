"""Synthetic signal lab and future gait-data ingestion."""
import csv
import io
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.ml.synthetic import build_template, evaluate_detection, generate
from app.models import Dataset, Experiment, GaitDataset
from app.schemas.api import SyntheticRequest
from app.services import pipeline, signals
from app.services.storage import save_upload
from app.services.summaries import primary_dataset
from app.signal_processing.filters import apply_pipeline
from app.signal_processing.io import read_table
from app.utils.jsonsafe import clean
import hashlib
import uuid

router = APIRouter(tags=["synthetic", "gait"])


@router.post("/synthetic", status_code=201)
def create_synthetic(body: SyntheticRequest, db: Session = Depends(get_db)):
    params = body.model_dump(exclude={"name", "composition_wt_pct", "template_experiment_id"})
    template_note = "parametric press/release pulse"
    if body.template_experiment_id:
        src = db.get(Experiment, body.template_experiment_id)
        ds = primary_dataset(src) if src else None
        fs = pipeline.latest_feature_set(db, ds.id) if ds else None
        if not fs:
            raise HTTPException(409, "The template experiment has no tap analysis yet.")
        sig = signals.get_signal(ds)
        y, _ = apply_pipeline(sig.v, sig.fs, fs.params.get("preprocessing_steps") or [])
        peaks = np.array([int(round(r["t_peak_s"] * sig.fs)) for r in pipeline.feature_rows(fs)])
        tpl = build_template(y, sig.fs, peaks, 1 / (fs.params.get("tap_rate_hz_used") or 8.0), source=f"experiment {src.name}")
        params["template"] = tpl
        template_note = f"empirical pulse template averaged from {tpl['n_taps_averaged']} taps of '{src.name}'"
    g = generate(params)
    exp = Experiment(name=f"[SYNTHETIC] {body.name}", composition_wt_pct=body.composition_wt_pct, is_synthetic=True,
                     sampling_interval_s=body.sampling_interval_s, duration_s=float(g["t"][-1]),
                     notes=f"SYNTHETIC data generated for software testing and algorithm validation ({template_note}). "
                           "Not an experimental measurement.")
    db.add(exp)
    db.flush()
    folder = get_settings().upload_dir / exp.id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}_synthetic.csv"
    with path.open("w") as fh:
        fh.write("# SYNTHETIC DATA - generated, not measured\n")
        fh.write(f"Sample Interval,{body.sampling_interval_s}\n")
        fh.write("time_s,voltage_v\n")
        for ti, vi in zip(g["t"], g["v"]):
            fh.write(f"{ti:.6f},{vi:.6g}\n")
    data = path.read_bytes()
    ds = Dataset(experiment_id=exp.id, original_filename="synthetic.csv", stored_path=str(path), file_size=len(data),
                 sha256=hashlib.sha256(data).hexdigest(), file_format="csv", status="uploaded",
                 analysis_config=dict(signals.DEFAULT_ANALYSIS_CONFIG), synthetic_truth=clean(g["truth"]))
    db.add(ds)
    db.flush()
    from app.api.datasets import _inspect_and_map
    _inspect_and_map(ds, exp)
    db.commit()
    return {"experiment_id": exp.id, "dataset_id": ds.id, "label": "SYNTHETIC", "n_samples": int(len(g["v"])),
            "duration_s": float(g["t"][-1]), "template": template_note}


@router.get("/synthetic/{experiment_id}/preview")
def synthetic_preview(experiment_id: str, db: Session = Depends(get_db), seconds: float = Query(3.0, gt=0, le=60)):
    exp = db.get(Experiment, experiment_id)
    if not exp or not exp.is_synthetic:
        raise HTTPException(404, "Synthetic experiment not found.")
    ds = primary_dataset(exp)
    sig = signals.get_signal(ds)
    n = int(seconds * sig.fs)
    truth = ds.synthetic_truth or {}
    return clean({"label": "SYNTHETIC", "t": sig.t[:n], "v": sig.v[:n],
                  "tap_times_s": [t for t in truth.get("tap_times_s", []) if t <= seconds],
                  "drift": {"t": truth.get("tap_times_s", [])[::10], "factor": truth.get("drift_factor", [])[::10]},
                  "params": truth.get("params")})


@router.post("/synthetic/{experiment_id}/evaluate")
def synthetic_evaluate(experiment_id: str, db: Session = Depends(get_db)):
    """Compare detected taps and anomaly flags with the known ground truth of a synthetic dataset."""
    exp = db.get(Experiment, experiment_id)
    if not exp or not exp.is_synthetic:
        raise HTTPException(404, "Synthetic experiment not found.")
    ds = primary_dataset(exp)
    fs = pipeline.latest_feature_set(db, ds.id) or pipeline.run_tap_detection(db, ds)
    truth = ds.synthetic_truth
    rows = pipeline.feature_rows(fs)
    rate = truth["params"]["tap_rate_hz"]
    det = evaluate_detection(truth["tap_times_s"], [r["t_peak_s"] for r in rows], tolerance_s=0.2 / rate)
    out = {"label": "SYNTHETIC", "tap_detection": det}
    ar = pipeline.run_anomaly(db, fs) if fs.n_taps >= 20 else None
    if ar:
        spikes = np.array(truth.get("spike_times_s", []))
        period = 1 / rate
        flagged_t = np.array([rows[i]["t_peak_s"] for i, f in enumerate(ar.flags) if f])
        hit = [bool(len(spikes) and np.min(np.abs(spikes - t)) < 0.7 * period) for t in flagged_t]
        spikes_found = [bool(len(flagged_t) and np.min(np.abs(flagged_t - s)) < 0.7 * period) for s in spikes]
        out["anomaly_detection"] = {"injected_spikes": int(len(spikes)), "flagged_taps": int(len(flagged_t)),
                                    "flags_near_injected_spike": int(sum(hit)),
                                    "spike_recall": float(np.mean(spikes_found)) if len(spikes) else None,
                                    "flag_precision": float(np.mean(hit)) if len(hit) else None}
    dm = pipeline.run_drift(db, fs)
    true_drift = truth["params"]["drift_pct"]
    out["drift"] = {"true_drift_pct": true_drift, "estimated_window_change_pct": dm.analysis["window_change"]["pct"],
                    "estimated_window_ci95": dm.analysis["window_change"].get("ci95"), "selected_model": dm.model_type,
                    "note": "True drift is the configured end-to-end gain change; the estimate compares first and last 50 s windows."}
    # amplitude accuracy: does the measured per-tap Vpp track the true pulse amplitude?
    prm = truth["params"]
    tt = np.asarray(truth["tap_times_s"]); gains = np.asarray(truth["tap_gains"])
    shape_ptp = (1 + float(prm.get("release_ratio", 0.45))) if truth.get("template_source") == "parametric" else None
    if shape_ptp and len(rows):
        tm = np.array([r["t_peak_s"] for r in rows]); vm = np.array([r["peak_to_peak_v"] for r in rows])
        j = np.clip(np.searchsorted(tt, tm), 1, len(tt) - 1)
        j = np.where(np.abs(tt[j - 1] - tm) < np.abs(tt[j] - tm), j - 1, j)
        ok = np.abs(tt[j] - tm) <= 0.2 / rate
        true_vpp = float(prm["pulse_amplitude_v"]) * gains[j[ok]] * shape_ptp
        meas = vm[ok]
        out["amplitude"] = {
            "matched_taps": int(ok.sum()),
            "median_true_vpp_v": float(np.median(true_vpp)), "median_measured_vpp_v": float(np.median(meas)),
            "median_bias_pct": float((np.median(meas) / np.median(true_vpp) - 1) * 100),
            "per_tap_correlation": float(np.corrcoef(meas, true_vpp)[0, 1]) if ok.sum() > 3 else None,
            "note": "True Vpp = amplitude x per-tap gain x (1 + release ratio) for the parametric pulse in continuous time. "
                    "Sampling, filtering and noise all contribute to the bias.",
        }
        # compensation recovery: the synthetic drift is a pure sensor-gain change, so ideal compensation returns
        # the drift-free amplitude. Report the residual drift (first vs last window) after each method.
        drift_factor = np.asarray(truth["drift_factor"])
        from app.drift.compensation import compensate
        t_ok, v_ok = tm[ok], meas
        rec = {"true_drift_pct": float(prm.get("drift_pct", 0.0))}
        for method, model in (("moving_reference", None), ("kalman", None), ("model_gain", "exponential"), ("robust_normalization", None)):
            try:
                cr = compensate(t_ok, v_ok, method=method, model=model)
            except ValueError:
                continue
            ser_t = np.asarray(cr["series"]["t"]); comp = np.asarray(cr["series"]["compensated"])
            first, last = comp[ser_t <= 50].mean(), comp[ser_t >= ser_t.max() - 50].mean()
            rec[f"{method}{'_' + model if model else ''}_residual_drift_pct"] = float((last / first - 1) * 100)
        raw_first, raw_last = v_ok[t_ok - t_ok.min() <= 50].mean(), v_ok[t_ok >= t_ok.max() - 50].mean()
        rec["uncompensated_drift_pct"] = float((raw_last / raw_first - 1) * 100)
        rec["true_gain_change_over_matched_taps_pct"] = float((drift_factor[j[ok]][-1] / drift_factor[j[ok]][0] - 1) * 100)
        out["compensation_recovery"] = rec
    return clean(out)


# ---------------- gait (future extension) ----------------
GAIT_SCHEMA = {
    "description": "Schema for future human-walking datasets. Not used for any model until validated gait data exist.",
    "required": {"time": "Time in seconds (column named time, t or time_s)"},
    "sensor_channels": {f"{side}_{loc}": f"{'Left' if side == 'L' else 'Right'} {name} piezo sensor (V)"
                        for side in ("L", "R") for loc, name in (("heel", "heel"), ("meta", "metatarsal / ball-of-foot"), ("toe", "toe"))},
    "optional_reference": {"imu_*": "IMU channels (acc_x, gyro_z, ...)", "force_*": "Force-plate channels (N)",
                           "L_HS / R_HS": "Reference heel-strike labels (1 at event sample, else 0)",
                           "L_TO / R_TO": "Reference toe-off labels", "subject_id, condition": "Metadata columns"},
    "minimum_sampling_hz": 500,
    "planned_models": ["Heel-strike detection", "Toe-off detection", "Gait-phase segmentation (TCN / BiLSTM)",
                       "Cadence", "Stance time", "Swing time", "Left-right symmetry index", "Gait variability",
                       "Abnormal gait pattern recognition (1D CNN)"],
    "validation_protocol": "Leave-one-subject-out cross-validation against force-plate or IMU reference events; report "
                           "event timing error (ms), cadence error, symmetry-index error and stability over days of wear.",
}


def _validate_gait(path: Path, fmt: str) -> dict:
    tbl = read_table(path, fmt)
    cols = [str(c) for c in tbl.column_names]
    lower = {c.lower(): c for c in cols}
    time_col = next((lower[k] for k in ("time", "t", "time_s") if k in lower), None)
    sensors = [c for c in cols if c in GAIT_SCHEMA["sensor_channels"]]
    labels = [c for c in cols if c in ("L_HS", "R_HS", "L_TO", "R_TO")]
    imu = [c for c in cols if c.lower().startswith("imu")]
    force = [c for c in cols if c.lower().startswith("force")]
    issues = []
    fs_hz = None
    if time_col:
        t = tbl.frame[time_col].to_numpy(float)
        d = np.diff(t[np.isfinite(t)])
        if len(d) and np.median(d) > 0:
            fs_hz = float(1 / np.median(d))
            if fs_hz < GAIT_SCHEMA["minimum_sampling_hz"]:
                issues.append(f"Sampling rate {fs_hz:.0f} Hz is below the recommended {GAIT_SCHEMA['minimum_sampling_hz']} Hz.")
    else:
        issues.append("No time column (time, t or time_s).")
    if not sensors:
        issues.append("No sensor channels matching L_heel, L_meta, L_toe, R_heel, R_meta, R_toe.")
    if not labels and not force and not imu:
        issues.append("No reference labels, force-plate or IMU channels: events cannot be validated.")
    ready = not issues
    return {"columns": cols, "time_column": time_col, "sensor_channels": sensors, "label_columns": labels,
            "imu_columns": imu, "force_columns": force, "n_rows": int(len(tbl.frame)), "sampling_hz": fs_hz,
            "issues": issues, "ready_for_model_development": ready,
            "status": "Ready for model development" if ready else "Stored; does not yet meet the requirements listed in issues"}


@router.get("/gait/schema")
def gait_schema():
    return GAIT_SCHEMA


@router.get("/gait/datasets")
def gait_list(db: Session = Depends(get_db)):
    return [clean({"id": g.id, "name": g.name, "original_filename": g.original_filename, "validation": g.validation,
                   "created_at": g.created_at}) for g in db.scalars(select(GaitDataset).order_by(GaitDataset.created_at.desc()))]


@router.post("/gait/datasets", status_code=201)
async def gait_upload(file: UploadFile = File(...), name: str = Form(..., min_length=1, max_length=200), db: Session = Depends(get_db)):
    if "\x00" in name:
        raise HTTPException(422, "Name must not contain NUL characters.")
    saved = await save_upload(file, subdir="gait")
    try:
        val = await run_in_threadpool(_validate_gait, Path(saved["path"]), saved["format"])
    except Exception as exc:  # noqa: BLE001
        Path(saved["path"]).unlink(missing_ok=True)
        raise HTTPException(422, f"Could not read gait file: {exc}") from exc
    g = GaitDataset(name=name, original_filename=saved["filename"], stored_path=saved["path"], validation=clean(val))
    db.add(g)
    db.commit()
    return clean({"id": g.id, "name": g.name, "validation": val})


@router.delete("/gait/datasets/{gait_id}", status_code=204)
def gait_delete(gait_id: str, db: Session = Depends(get_db)):
    g = db.get(GaitDataset, gait_id)
    if not g:
        raise HTTPException(404, "Gait dataset not found.")
    Path(g.stored_path).unlink(missing_ok=True)
    db.delete(g)
    db.commit()
