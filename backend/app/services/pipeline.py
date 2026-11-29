"""Analysis pipeline: tap detection -> features -> anomaly detection -> drift -> compensation.

Every step persists its result so that results survive restarts and can be compared later.
"""
from __future__ import annotations

import logging
import warnings

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.anomaly.detector import run_anomaly_detection
from app.drift.analysis import analyse_drift
from app.drift.compensation import compensate
from app.models import AnomalyResult, AppSetting, CompensationResult, Dataset, DriftModel, TapFeature, TapFeatureSet
from app.services.signals import get_signal
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE, apply_pipeline
from app.signal_processing.spectral import snr_metrics
from app.signal_processing.taps import DEFAULT_PARAMS as TAP_DEFAULTS
from app.signal_processing.taps import FEATURE_COLUMNS, amplitude_diagnostics, detect_taps, detection_summary, extract_features
from app.utils.jsonsafe import clean

log = logging.getLogger(__name__)
warnings.filterwarnings("ignore", module="sklearn.gaussian_process")

DEFAULT_SETTINGS = {
    "tap_detection": {**TAP_DEFAULTS},
    "preprocessing": DEFAULT_TAP_PIPELINE,
    "anomaly": {"method": "isolation_forest", "contamination": 0.01},
    "drift": {"metric": "peak_to_peak_v", "window_s": 50.0, "moving_window_s": 20.0},
    "compensation": {"method": "moving_reference", "window_s": 30.0, "calibration_fraction": 0.5},
    "mains_frequency_hz": 50.0,
}


def get_app_settings(db: Session) -> dict:
    row = db.get(AppSetting, "defaults")
    merged = {k: (v.copy() if isinstance(v, dict) else v) for k, v in DEFAULT_SETTINGS.items()}
    if row:
        for k, v in row.value.items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k].update(v)
            else:
                merged[k] = v
    return merged


def feature_rows(fs: TapFeatureSet) -> list[dict]:
    return [{c: getattr(f, c) for c in FEATURE_COLUMNS} for f in fs.features]


def latest_feature_set(db: Session, dataset_id: str) -> TapFeatureSet | None:
    return db.scalars(select(TapFeatureSet).where(TapFeatureSet.dataset_id == dataset_id)
                      .order_by(TapFeatureSet.created_at.desc())).first()


def run_tap_detection(db: Session, ds: Dataset, params: dict | None = None, preprocessing: list | None = None) -> TapFeatureSet:
    settings = get_app_settings(db)
    sig = get_signal(ds)
    if len(sig.v) < 500 or sig.t[-1] - sig.t[0] < 2.0:
        raise ValueError(f"The analysis window holds {len(sig.v)} samples over {sig.t[-1] - sig.t[0]:.2f} s; at least 500 "
                         "samples and 2 s are needed. Widen the analysis window on the experiment page.")
    steps = preprocessing if preprocessing is not None else settings["preprocessing"]
    for st in steps:
        if st.get("type") in ("notch", "mains_subtract") and "freq_hz" not in st:
            st["freq_hz"] = settings["mains_frequency_hz"]
    y, log_steps = apply_pipeline(sig.v, sig.fs, steps)
    p = {**settings["tap_detection"], **(params or {})}
    det = detect_taps(y, sig.fs, p)
    rows = extract_features(y, sig.fs, det)
    summary = detection_summary(rows, det, sig.duration_s, sig.fs)
    summary["amplitude_diagnostics"] = amplitude_diagnostics(y, sig.fs, rows, det, raw=sig.v)
    snr = snr_metrics(sig.v, y, sig.fs, det.tap_rate_hz, settings["mains_frequency_hz"])
    summary.update({"preprocessing": log_steps, "provenance": sig.provenance, "joins_s": sig.joins_s, "spectral": snr,
                    "has_force_reference": sig.force is not None})
    fs = TapFeatureSet(dataset_id=ds.id, params=clean({**det.params, "preprocessing_steps": steps}), n_taps=len(rows),
                       summary=clean(summary))
    db.add(fs)
    db.flush()
    db.bulk_insert_mappings(TapFeature, [clean({**r, "feature_set_id": fs.id}) for r in rows])
    db.commit()
    db.refresh(fs)
    return fs


def run_anomaly(db: Session, fs: TapFeatureSet, params: dict | None = None) -> AnomalyResult:
    settings = get_app_settings(db)
    p = {**settings["anomaly"], **(params or {})}
    rows = feature_rows(fs)
    res = run_anomaly_detection(rows, p)
    ar = AnomalyResult(feature_set_id=fs.id, method=p["method"], params=clean(p), n_anomalies=res["report"]["n_anomalies"],
                       threshold=res["threshold"], scores=clean(res["scores"]), flags=clean(res["flags"]), report=clean(res["report"]))
    db.add(ar)
    db.commit()
    db.refresh(ar)
    return ar


def run_drift(db: Session, fs: TapFeatureSet, params: dict | None = None) -> DriftModel:
    settings = get_app_settings(db)
    p = {**settings["drift"], **(params or {})}
    rows = feature_rows(fs)
    metric = p.get("metric", "peak_to_peak_v")
    t = np.array([r["t_peak_s"] for r in rows])
    v = np.array([r[metric] if r[metric] is not None else np.nan for r in rows], float)
    if metric == "negative_peak_v":
        v = -v
    b = np.array([r["local_baseline_v"] for r in rows])
    joins = fs.summary.get("joins_s", []) or []
    full_change = None
    if joins:
        # drift is only meaningful within one continuous capture
        from app.drift.analysis import window_change
        full_change = window_change(t[np.isfinite(v)], v[np.isfinite(v)], float(p["window_s"]))
        m = t < joins[0]
        t, v, b = t[m], v[m], b[m]
    res = analyse_drift(t, v, b, window_s=float(p["window_s"]), moving_window_s=float(p["moving_window_s"]),
                        has_force_reference=bool(fs.summary.get("has_force_reference")))
    res["metric"] = metric
    res["joins_s"] = joins
    diag = (fs.summary or {}).get("amplitude_diagnostics") or {}
    if diag.get("warnings"):
        res["amplitude_warnings"] = diag["warnings"]
    if diag.get("noise_dominated"):
        res["stability"] = {**res["stability"], "label": "not measurable", "label_from_data": res["stability"]["label"],
                            "explanation": ("The per-tap amplitude is less than twice the peak-to-peak of noise alone, so the "
                                            "measured change mostly reflects noise and tap selection. Changing only the tap "
                                            "acceptance threshold moved this recording's first-versus-last change from -0.2% to "
                                            "-15.8% during the audit. No stability statement is made.")}
    if joins:
        res["analysed_segment_s"] = [0.0, float(joins[0])]
        res["change_across_join"] = full_change
        res["join_warning"] = (f"This recording concatenates separate captures (join at {joins[0]:.0f} s). Drift is analysed "
                               f"only within the continuous capture (0 to {joins[0]:.0f} s). Across the join the output changes "
                               f"by {full_change['pct']:+.1f}%, which reflects the change of capture, not sensor drift."
                               if full_change and full_change.get("pct") is not None else
                               "This recording concatenates separate captures; drift is analysed before the first join only.")
    fit = res["fit"]
    dm = DriftModel(feature_set_id=fs.id, metric=metric, model_type=fit["selected_model"],
                    params=clean(fit["summary"]), fit_stats=clean(fit["models"]), analysis=clean(res))
    db.add(dm)
    db.commit()
    db.refresh(dm)
    return dm


def run_compensation(db: Session, dm: DriftModel, params: dict | None = None) -> CompensationResult:
    settings = get_app_settings(db)
    p = {**settings["compensation"], **(params or {})}
    fs = db.get(TapFeatureSet, dm.feature_set_id)
    rows = feature_rows(fs)
    t = np.array([r["t_peak_s"] for r in rows])
    v = np.array([r[dm.metric] for r in rows], float)
    if dm.metric == "negative_peak_v":
        v = -v
    ok = np.isfinite(v) & (v > 0)
    seg = dm.analysis.get("analysed_segment_s")
    if seg:
        ok &= t < seg[1]
    method = p.get("method", "moving_reference")
    res = compensate(t[ok], v[ok], method=method, model=p.get("model"),
                     calibration_fraction=float(p.get("calibration_fraction", 0.5)),
                     window_s=float(p.get("window_s", 30.0)), reference=p.get("reference", "initial"))
    res["metrics"]["limitation"] = dm.analysis.get("limitation")
    cr = CompensationResult(drift_model_id=dm.id, method=method, params=clean(p), metrics=clean(res["metrics"]),
                            series=clean(res["series"]))
    db.add(cr)
    db.commit()
    db.refresh(cr)
    return cr


def run_full_analysis(db: Session, ds: Dataset, progress=lambda f, m: None) -> dict:
    progress(0.1, "Detecting taps and extracting features")
    fs = run_tap_detection(db, ds)
    progress(0.45, "Running anomaly detection")
    ar = run_anomaly(db, fs) if fs.n_taps >= 20 else None
    progress(0.65, "Analysing drift")
    dm = run_drift(db, fs) if fs.n_taps >= 30 else None
    progress(0.85, "Evaluating drift compensation")
    cr = run_compensation(db, dm) if dm is not None and fs.n_taps >= 40 else None
    return {"feature_set_id": fs.id, "n_taps": fs.n_taps, "anomaly_result_id": ar.id if ar else None,
            "drift_model_id": dm.id if dm else None, "compensation_result_id": cr.id if cr else None}
