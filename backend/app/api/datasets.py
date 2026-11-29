import csv
import io
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.deps import get_dataset_or_404, get_experiment_or_404, require_ready
from app.database.session import get_db
from app.models import Dataset, Experiment
from app.schemas.api import AnalysisConfig, ColumnMapping, DatasetOut, SignalRequest, SpectrumRequest
from app.services import signals
from app.services.pipeline import get_app_settings
from app.services.storage import save_upload
from app.signal_processing.filters import FilterError, apply_pipeline
from app.signal_processing.io import ParseError, decimate_minmax, inspect_table
from app.signal_processing.spectral import amplitude_spectrum, estimate_tap_rate, snr_metrics, welch_psd
from app.utils.jsonsafe import clean

router = APIRouter(tags=["datasets"])


MIN_SAMPLES = 500  # below this there are too few taps for detection thresholds, anomaly baselines or drift windows


def _inspect_and_map(ds: Dataset, exp: Experiment, mapping: dict | None = None) -> None:
    """Inspect the file. With an explicit mapping (from the mapping UI) the user's choices are used as given."""
    tbl = signals.load_table(ds)
    m = mapping or {}
    user_dt = m.get("sampling_interval_s") or exp.sampling_interval_s
    force_arg = (m.get("force_column") or "") if mapping is not None else None
    ins = inspect_table(tbl, m.get("time_column"), m.get("value_column"), force_arg, user_dt)
    if (ins.get("n_rows") or 0) < MIN_SAMPLES:
        msg = (f"The file has {ins.get('n_rows') or 0} data rows; at least {MIN_SAMPLES} are needed to detect taps and "
               "measure drift.")
        ins.setdefault("warnings", []).insert(0, msg)
        ins["error"] = msg
        ds.inspection = clean(ins)
        ds.status = "error"
        if ds.analysis_config is None:
            ds.analysis_config = dict(signals.DEFAULT_ANALYSIS_CONFIG)
        return
    ds.inspection = clean(ins)
    complete = bool(ins.get("time_column") and ins.get("value_column") and ins.get("sampling_interval_s"))
    if complete and (mapping is not None or not ins.get("needs_mapping")):
        ds.column_mapping = {"time_column": ins["time_column"], "value_column": ins["value_column"],
                             "force_column": ins.get("force_column") or None,
                             "sampling_interval_s": ins["sampling_interval_s"]}
        ds.status = "ready"
    else:
        ds.status = "needs_mapping"
    if ds.analysis_config is None:
        ds.analysis_config = dict(signals.DEFAULT_ANALYSIS_CONFIG)


def _ds_out(ds: Dataset) -> DatasetOut:
    o = DatasetOut.model_validate(ds)
    o.is_synthetic = ds.experiment.is_synthetic if ds.experiment else False
    return o


@router.post("/experiments/{experiment_id}/datasets", response_model=DatasetOut, status_code=201)
async def upload_dataset(file: UploadFile = File(...),
                         segment_mode: Literal["first", "single", "concatenate"] = Form("first"),
                         window_start_s: float | None = Form(None, ge=0), window_end_s: float | None = Form(None, gt=0),
                         exp: Experiment = Depends(get_experiment_or_404), db: Session = Depends(get_db)):
    if window_start_s is not None and window_end_s is not None and window_end_s <= window_start_s:
        raise HTTPException(422, "Window end must be after window start.")
    saved = await save_upload(file, subdir=exp.id)
    # Parsing and inspecting a large file takes seconds of CPU; run it in the thread pool so the event loop keeps
    # serving other requests.
    return await run_in_threadpool(_store_upload, saved, exp, db, segment_mode, window_start_s, window_end_s)


def _store_upload(saved: dict, exp: Experiment, db: Session, segment_mode: str, window_start_s: float | None,
                  window_end_s: float | None) -> DatasetOut:
    ds = Dataset(experiment_id=exp.id, original_filename=saved["filename"], stored_path=saved["path"],
                 file_size=saved["size"], sha256=saved["sha256"], file_format=saved["format"], status="uploaded",
                 analysis_config={**signals.DEFAULT_ANALYSIS_CONFIG,
                                  "segment_mode": segment_mode,
                                  "window_start_s": window_start_s, "window_end_s": window_end_s})
    db.add(ds)
    db.flush()
    try:
        _inspect_and_map(ds, exp)
    except ParseError as exc:
        ds.status = "error"
        ds.inspection = {"error": str(exc), "warnings": [str(exc)]}
    if ds.status == "ready" and not exp.sampling_interval_s:
        exp.sampling_interval_s = ds.column_mapping["sampling_interval_s"]
    db.commit()
    db.refresh(ds)
    if ds.status == "error":
        raise HTTPException(422, ds.inspection["error"])
    return _ds_out(ds)


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
def get_dataset(ds: Dataset = Depends(get_dataset_or_404)):
    return _ds_out(ds)


@router.get("/datasets/{dataset_id}/preview")
def preview(ds: Dataset = Depends(get_dataset_or_404), rows: int = Query(20, ge=1, le=200)):
    tbl = signals.load_table(ds)
    head = tbl.frame.head(rows)
    return clean({"columns": tbl.column_names, "rows": head.to_numpy().tolist(), "metadata": tbl.metadata,
                  "header_row": tbl.header_row, "data_start_row": tbl.data_start_row, "n_rows": len(tbl.frame)})


@router.put("/datasets/{dataset_id}/mapping", response_model=DatasetOut)
def set_mapping(body: ColumnMapping, ds: Dataset = Depends(get_dataset_or_404), db: Session = Depends(get_db)):
    tbl = signals.load_table(ds)
    for c in (body.time_column, body.value_column, body.force_column):
        if c is not None and c not in tbl.column_names:
            raise HTTPException(422, f"Column '{c}' not found. Available: {tbl.column_names}")
    if body.time_column == body.value_column:
        raise HTTPException(422, "Time and value columns must differ.")
    _inspect_and_map(ds, ds.experiment, body.model_dump())
    signals.invalidate(ds.id)
    db.commit()
    db.refresh(ds)
    return _ds_out(ds)


@router.put("/datasets/{dataset_id}/analysis-config", response_model=DatasetOut)
def set_analysis_config(body: AnalysisConfig, ds: Dataset = Depends(get_dataset_or_404), db: Session = Depends(get_db)):
    segs = (ds.inspection or {}).get("segments", [])
    if body.segment_index >= max(1, len(segs)):
        raise HTTPException(422, f"Segment {body.segment_index} does not exist; the file has {len(segs)} capture(s).")
    if body.window_start_s is not None and body.window_end_s is not None and body.window_end_s <= body.window_start_s:
        raise HTTPException(422, "Window end must be after window start.")
    ds.analysis_config = body.model_dump()
    db.commit()
    db.refresh(ds)
    return _ds_out(ds)


@router.get("/datasets/{dataset_id}/download")
def download(ds: Dataset = Depends(get_dataset_or_404)):
    return FileResponse(ds.stored_path, filename=ds.original_filename, media_type="application/octet-stream")


def _signal_or_422(ds: Dataset):
    require_ready(ds)
    try:
        return signals.get_signal(ds)
    except (ParseError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


def _process(sig, steps):
    try:
        return apply_pipeline(sig.v, sig.fs, [s.as_dict() for s in steps])
    except FilterError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/datasets/{dataset_id}/signal")
def get_signal_view(body: SignalRequest, ds: Dataset = Depends(get_dataset_or_404)):
    sig = _signal_or_422(ds)
    y, log = _process(sig, body.steps)
    a = int((body.start_s or 0) * sig.fs)
    b = int(min(len(sig.v), (body.end_s * sig.fs) if body.end_s else len(sig.v)))
    if b - a < 2:
        raise HTTPException(422, "Requested range is empty.")
    t = sig.t[a:b]
    out = {"dt": sig.dt, "fs": sig.fs, "duration_s": sig.duration_s, "joins_s": sig.joins_s, "provenance": sig.provenance,
           "applied_steps": log, "range": [float(t[0]), float(t[-1])], "n_samples_in_range": int(b - a),
           "decimated": (b - a) > body.max_points}
    tp, yp = decimate_minmax(t, y[a:b], body.max_points)
    out["processed"] = {"t": tp, "v": yp}
    if body.include_raw:
        tr, vr = decimate_minmax(t, sig.v[a:b], body.max_points)
        out["raw"] = {"t": tr, "v": vr}
    seg = y[a:b]
    out["stats"] = {"processed_std": float(np.std(seg)), "raw_std": float(np.std(sig.v[a:b])),
                    "processed_min": float(seg.min()), "processed_max": float(seg.max())}
    return clean(out)


@router.post("/datasets/{dataset_id}/spectrum")
def spectrum(body: SpectrumRequest, ds: Dataset = Depends(get_dataset_or_404), db: Session = Depends(get_db)):
    sig = _signal_or_422(ds)
    y, log = _process(sig, body.steps)
    n = int(min(len(y), body.seconds * sig.fs))
    raw, proc = sig.v[:n], y[:n]
    fmax = body.max_frequency_hz or sig.fs / 2
    res = {"method": body.method, "applied_steps": log, "fs": sig.fs, "seconds_used": n / sig.fs}
    for label, x in (("raw", raw), ("processed", proc)):
        if body.method == "fft":
            f, a = amplitude_spectrum(x, sig.fs, max_seconds=None)
            unit = "V (amplitude)"
        else:
            f, a = welch_psd(x, sig.fs, body.segment_seconds)
            unit = "V²/Hz"
        m = f <= fmax
        f2, a2 = f[m], a[m]
        if len(f2) > 6000:
            idx = np.linspace(0, len(f2) - 1, 6000).astype(int)
            f2, a2 = f2[idx], a2[idx]
        res[label] = {"f": f2, "a": a2}
    res["unit"] = unit
    settings = get_app_settings(db)
    tap = estimate_tap_rate(proc if body.steps else apply_pipeline(raw, sig.fs, settings["preprocessing"])[0], sig.fs)
    res["tap_frequency_hz"] = tap
    res["mains_frequency_hz"] = settings["mains_frequency_hz"]
    res["snr"] = snr_metrics(raw, proc, sig.fs, tap, settings["mains_frequency_hz"])
    return clean(res)


@router.post("/datasets/{dataset_id}/signal/export")
def export_signal(body: SignalRequest, ds: Dataset = Depends(get_dataset_or_404)):
    sig = _signal_or_422(ds)
    y, log = _process(sig, body.steps)
    a = int((body.start_s or 0) * sig.fs)
    b = int(min(len(sig.v), (body.end_s * sig.fs) if body.end_s else len(sig.v)))
    buf = io.StringIO()
    buf.write(f"# Processed signal export from '{ds.original_filename}'\n# Steps: {'; '.join(log) or 'none'}\n")
    buf.write("# " + "; ".join(sig.provenance) + "\n")
    w = csv.writer(buf)
    w.writerow(["time_s", "raw_v", "processed_v"])
    for i in range(a, b):
        w.writerow([f"{sig.t[i]:.6f}", f"{sig.v[i]:.6g}", f"{y[i]:.6g}"])
    buf.seek(0)
    name = ds.original_filename.rsplit(".", 1)[0] + "_processed.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
