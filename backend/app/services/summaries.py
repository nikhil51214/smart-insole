"""Helpers that assemble the latest results for an experiment."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AnomalyResult, CompensationResult, Dataset, DriftModel, Experiment, TapFeatureSet
from app.services.pipeline import latest_feature_set


def latest_results(db: Session, exp: Experiment) -> dict | None:
    ds = primary_dataset(exp)
    if not ds:
        return None
    fs = latest_feature_set(db, ds.id)
    if not fs:
        return {"dataset_id": ds.id}
    ar = db.scalars(select(AnomalyResult).where(AnomalyResult.feature_set_id == fs.id).order_by(AnomalyResult.created_at.desc())).first()
    dm = db.scalars(select(DriftModel).where(DriftModel.feature_set_id == fs.id).order_by(DriftModel.created_at.desc())).first()
    cr = None
    if dm:
        cr = db.scalars(select(CompensationResult).where(CompensationResult.drift_model_id == dm.id)
                        .order_by(CompensationResult.created_at.desc())).first()
    s = fs.summary or {}
    return {
        "dataset_id": ds.id, "feature_set_id": fs.id, "n_taps": fs.n_taps, "analysed_at": fs.created_at.isoformat(),
        "median_vpp_v": s.get("median_vpp_v"), "median_tap_snr_db": s.get("median_tap_snr_db"),
        "detection_ratio": s.get("detection_ratio"), "detection_mode": s.get("detection_mode"),
        "spectral_snr_db": (s.get("spectral") or {}).get("raw", {}).get("snr_db"),
        "anomaly_result_id": ar.id if ar else None, "anomaly_fraction": ar.report.get("anomaly_fraction") if ar else None,
        "drift_model_id": dm.id if dm else None,
        "drift_pct": dm.analysis.get("window_change", {}).get("pct") if dm else None,
        "stability_label": dm.analysis.get("stability", {}).get("label") if dm else None,
        "compensation_result_id": cr.id if cr else None,
        "compensation_improves": cr.metrics.get("improves_stability") if cr else None,
        "robust_anomaly_rate": ar.report.get("robust_z_rate") if ar else None,
        "vpp_to_noise_floor_ratio": (s.get("amplitude_diagnostics") or {}).get("vpp_to_noise_floor_ratio"),
        "noise_dominated": (s.get("amplitude_diagnostics") or {}).get("noise_dominated"),
        "sampling_interval_ms": 1000.0 / s["sampling_frequency_hz"] if s.get("sampling_frequency_hz") else None,
    }


def primary_dataset(exp: Experiment) -> Dataset | None:
    ready = [d for d in exp.datasets if d.status == "ready"]
    return ready[-1] if ready else (exp.datasets[-1] if exp.datasets else None)


def latest_drift(db: Session, fs: TapFeatureSet) -> DriftModel | None:
    return db.scalars(select(DriftModel).where(DriftModel.feature_set_id == fs.id).order_by(DriftModel.created_at.desc())).first()


def latest_anomaly(db: Session, fs: TapFeatureSet) -> AnomalyResult | None:
    return db.scalars(select(AnomalyResult).where(AnomalyResult.feature_set_id == fs.id).order_by(AnomalyResult.created_at.desc())).first()


def latest_compensation(db: Session, dm: DriftModel) -> CompensationResult | None:
    return db.scalars(select(CompensationResult).where(CompensationResult.drift_model_id == dm.id)
                      .order_by(CompensationResult.created_at.desc())).first()
