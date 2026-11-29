"""Tap detection, anomaly detection, drift and compensation endpoints."""
import csv
import io

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_dataset_or_404, get_drift_or_404, get_feature_set_or_404, require_ready
from app.database.session import get_db
from app.models import AnomalyResult, CompensationResult, Dataset, DriftModel, TapFeatureSet
from app.schemas.api import AnomalyRequest, CompensationRequest, DriftRequest, TapPreviewRequest, TapRunRequest
from app.services import pipeline, signals
from app.services.summaries import latest_anomaly, latest_compensation, latest_drift
from app.signal_processing.filters import FilterError, apply_pipeline
from app.signal_processing.io import decimate_minmax
from app.signal_processing.taps import FEATURE_COLUMNS, FEATURE_DEFINITIONS, detect_taps, detection_summary, extract_features
from app.utils.jsonsafe import clean

router = APIRouter(tags=["analysis"])


def _fs_payload(fs: TapFeatureSet, include_rows: bool = True) -> dict:
    out = {"id": fs.id, "dataset_id": fs.dataset_id, "params": fs.params, "n_taps": fs.n_taps, "summary": fs.summary,
           "created_at": fs.created_at.isoformat(), "feature_definitions": FEATURE_DEFINITIONS}
    if include_rows:
        out["features"] = pipeline.feature_rows(fs)
    return clean(out)


# ---------------- taps ----------------
@router.post("/datasets/{dataset_id}/taps/preview")
def taps_preview(body: TapPreviewRequest, ds: Dataset = Depends(get_dataset_or_404), db: Session = Depends(get_db)):
    """Interactive preview: detection over the full signal (for consistent thresholds), returning one time range."""
    require_ready(ds)
    sig = signals.get_signal(ds)
    settings = pipeline.get_app_settings(db)
    steps = [s.as_dict() for s in body.preprocessing] if body.preprocessing is not None else settings["preprocessing"]
    try:
        y, _ = apply_pipeline(sig.v, sig.fs, steps)
    except FilterError as exc:
        raise HTTPException(422, str(exc)) from exc
    det = detect_taps(y, sig.fs, body.params.model_dump())
    rows = extract_features(y, sig.fs, det)
    a, b = int(body.start_s * sig.fs), int(min(len(y), body.end_s * sig.fs))
    if b - a < 10:
        raise HTTPException(422, "Preview range is empty.")
    t = sig.t[a:b]
    tp, yp = decimate_minmax(t, y[a:b], 6000)
    sel = [r for r in rows if body.start_s <= r["t_peak_s"] <= body.end_s]
    pk = det.peaks[(det.peaks >= a) & (det.peaks < b)]
    sigma = det.sigma[a:b]
    thr_t, thr = decimate_minmax(t, float(det.params["threshold_k"]) * sigma, 400)
    return clean({"signal": {"t": tp, "v": yp}, "peaks": {"t": sig.t[pk], "v": y[pk]}, "taps": sel,
                  "threshold": {"t": thr_t, "v": thr if det.polarity == "positive" else -thr},
                  "summary": detection_summary(rows, det, sig.duration_s, sig.fs), "params_used": det.params})


@router.post("/datasets/{dataset_id}/taps")
def taps_run(body: TapRunRequest, ds: Dataset = Depends(get_dataset_or_404), db: Session = Depends(get_db)):
    require_ready(ds)
    try:
        fs = pipeline.run_tap_detection(db, ds, body.params.model_dump(),
                                        [s.as_dict() for s in body.preprocessing] if body.preprocessing is not None else None)
    except FilterError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _fs_payload(fs)


@router.get("/datasets/{dataset_id}/taps/latest")
def taps_latest(ds: Dataset = Depends(get_dataset_or_404), db: Session = Depends(get_db), include_rows: bool = True):
    fs = pipeline.latest_feature_set(db, ds.id)
    if not fs:
        raise HTTPException(404, "No tap detection has been run for this dataset yet.")
    return _fs_payload(fs, include_rows)


@router.get("/feature-sets/{feature_set_id}/csv")
def taps_csv(fs: TapFeatureSet = Depends(get_feature_set_or_404)):
    buf = io.StringIO()
    buf.write(f"# Per-tap features, feature set {fs.id}, dataset {fs.dataset_id}\n")
    buf.write(f"# Detection: mode={fs.params.get('mode_used')} polarity={fs.params.get('polarity_used')} "
              f"tap_rate_hz={fs.params.get('tap_rate_hz_used')}\n")
    w = csv.writer(buf)
    w.writerow(FEATURE_COLUMNS)
    for r in pipeline.feature_rows(fs):
        w.writerow(["" if r[c] is None else r[c] for c in FEATURE_COLUMNS])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="tap_features_{fs.id[:8]}.csv"'})


# ---------------- anomaly ----------------
def _ar_payload(ar: AnomalyResult, fs: TapFeatureSet) -> dict:
    rows = pipeline.feature_rows(fs)
    return clean({"id": ar.id, "feature_set_id": fs.id, "method": ar.method, "params": ar.params, "threshold": ar.threshold,
                  "n_anomalies": ar.n_anomalies, "report": ar.report, "scores": ar.scores, "flags": ar.flags,
                  "t": [r["t_peak_s"] for r in rows], "features": {c: [r[c] for r in rows] for c in
                  ("peak_to_peak_v", "pulse_width_ms", "pos_neg_ratio", "energy_v2s", "snr_db", "noise_rms_v")},
                  "created_at": ar.created_at.isoformat()})


@router.post("/feature-sets/{feature_set_id}/anomaly")
def anomaly_run(body: AnomalyRequest, fs: TapFeatureSet = Depends(get_feature_set_or_404), db: Session = Depends(get_db)):
    try:
        ar = pipeline.run_anomaly(db, fs, body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _ar_payload(ar, fs)


@router.get("/feature-sets/{feature_set_id}/anomaly/latest")
def anomaly_latest(fs: TapFeatureSet = Depends(get_feature_set_or_404), db: Session = Depends(get_db)):
    ar = latest_anomaly(db, fs)
    if not ar:
        raise HTTPException(404, "No anomaly analysis yet.")
    return _ar_payload(ar, fs)


@router.get("/feature-sets/{feature_set_id}/pulses")
def pulse_shapes(fs: TapFeatureSet = Depends(get_feature_set_or_404), db: Session = Depends(get_db), n_normal: int = 30):
    """Waveforms of anomalous taps and a random sample of normal taps (for overlay plots)."""
    ar = latest_anomaly(db, fs)
    ds = db.get(Dataset, fs.dataset_id)
    sig = signals.get_signal(ds)
    steps = fs.params.get("preprocessing_steps") or pipeline.get_app_settings(db)["preprocessing"]
    y, _ = apply_pipeline(sig.v, sig.fs, steps)
    rows = pipeline.feature_rows(fs)
    rate = fs.params.get("tap_rate_hz_used") or 8.0
    pre, post = int(0.3 / rate * sig.fs), int(0.7 / rate * sig.fs)
    flags = ar.flags if ar else [False] * len(rows)
    anom = [i for i, f in enumerate(flags) if f][:40]
    rng = np.random.default_rng(0)
    normal_pool = [i for i, f in enumerate(flags) if not f]
    normal = sorted(rng.choice(normal_pool, size=min(n_normal, len(normal_pool)), replace=False).tolist()) if normal_pool else []

    def wave(i):
        k = int(round(rows[i]["t_peak_s"] * sig.fs))
        a, b = max(0, k - pre), min(len(y), k + post)
        return {"tap_index": i, "t_peak_s": rows[i]["t_peak_s"], "t_ms": ((np.arange(a, b) - k) / sig.fs * 1e3), "v": y[a:b]}

    return clean({"anomalous": [wave(i) for i in anom], "normal": [wave(i) for i in normal]})


# ---------------- drift ----------------
def _dm_payload(dm: DriftModel, fs: TapFeatureSet) -> dict:
    rows = pipeline.feature_rows(fs)
    v = [r[dm.metric] for r in rows]
    if dm.metric == "negative_peak_v":
        v = [-x if x is not None else None for x in v]
    t = np.array([r["t_peak_s"] for r in rows])
    fit = dm.analysis["fit"]
    seg = dm.analysis.get("analysed_segment_s")
    t_fit = t[t < seg[1]] if seg else t
    curves = {}
    for name, m in fit["models"].items():
        p = m["params"]
        tt = np.linspace(t_fit.min(), t_fit.max(), 300) - t_fit.min()
        if name == "constant":
            yy = np.full_like(tt, p[0])
        elif name == "linear":
            yy = p[0] + p[1] * tt
        else:
            yy = p[0] + p[1] * np.exp(-tt / p[2])
        curves[name] = {"t": (tt + t_fit.min()), "v": yy}
    return clean({"id": dm.id, "feature_set_id": fs.id, "metric": dm.metric, "model_type": dm.model_type, "params": dm.params,
                  "fit_stats": dm.fit_stats, "analysis": dm.analysis, "series": {"t": t, "v": v}, "curves": curves,
                  "created_at": dm.created_at.isoformat()})


@router.post("/feature-sets/{feature_set_id}/drift")
def drift_run(body: DriftRequest, fs: TapFeatureSet = Depends(get_feature_set_or_404), db: Session = Depends(get_db)):
    try:
        dm = pipeline.run_drift(db, fs, body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _dm_payload(dm, fs)


@router.get("/feature-sets/{feature_set_id}/drift/latest")
def drift_latest(fs: TapFeatureSet = Depends(get_feature_set_or_404), db: Session = Depends(get_db)):
    dm = latest_drift(db, fs)
    if not dm:
        raise HTTPException(404, "No drift analysis yet.")
    return _dm_payload(dm, fs)


def _cr_payload(cr: CompensationResult) -> dict:
    return clean({"id": cr.id, "drift_model_id": cr.drift_model_id, "method": cr.method, "params": cr.params,
                  "metrics": cr.metrics, "series": cr.series, "created_at": cr.created_at.isoformat()})


@router.post("/drift-models/{drift_model_id}/compensate")
def compensate_run(body: CompensationRequest, dm: DriftModel = Depends(get_drift_or_404), db: Session = Depends(get_db)):
    try:
        cr = pipeline.run_compensation(db, dm, body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _cr_payload(cr)


@router.get("/drift-models/{drift_model_id}/compensation/latest")
def compensation_latest(dm: DriftModel = Depends(get_drift_or_404), db: Session = Depends(get_db)):
    cr = latest_compensation(db, dm)
    if not cr:
        raise HTTPException(404, "No compensation run yet.")
    return _cr_payload(cr)


@router.get("/drift-models/{drift_model_id}/compensation/compare")
def compensation_compare(dm: DriftModel = Depends(get_drift_or_404), db: Session = Depends(get_db)):
    """Run every compensation method with default settings and tabulate held-out performance."""
    out = []
    for method, model in (("moving_reference", None), ("kalman", None), ("model_gain", "exponential"),
                          ("model_gain", "linear"), ("robust_normalization", None)):
        try:
            cr = pipeline.run_compensation(db, dm, {"method": method, "model": model})
            m = cr.metrics
            out.append({"method": method, "model": model, "result_id": cr.id,
                        "held_out_slope_before": m["held_out"]["before"]["slope_pct_per_100s"],
                        "held_out_slope_after": m["held_out"]["after"]["slope_pct_per_100s"],
                        "drift_reduction_pct": m["drift_trend_reduction_pct_held_out"],
                        "tap_to_tap_ratio": m["tap_to_tap_variability_ratio_held_out"],
                        "improves_stability": m["improves_stability"]})
        except ValueError as exc:
            out.append({"method": method, "model": model, "error": str(exc)})
    return clean({"drift_model_id": dm.id, "methods": out,
                  "note": "All methods evaluated on the same held-out segment (second half of the recording)."})
