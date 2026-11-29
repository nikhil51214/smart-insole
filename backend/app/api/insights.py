"""Material comparison, material optimisation and overview endpoints."""
from collections import defaultdict

import numpy as np
from fastapi import Response, APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import (AnomalyResult, Dataset, Experiment, MaterialComparison, OptimizationRecommendation, ReferencePoint,
                        TapFeatureSet)
from app.optimization.gp import run_optimization
from app.schemas.api import ComparisonRequest, OptimizationRequest, ReferencePointIn
from app.services.comparison import CRITERIA, DEFAULT_WEIGHTS, experiment_metrics, score
from app.services.pipeline import feature_rows, latest_feature_set
from app.services.summaries import latest_anomaly, latest_drift, latest_results, primary_dataset
from app.utils.jsonsafe import clean

router = APIRouter(tags=["insights"])


def _collect(db: Session, ids: list[str] | None, include_synthetic: bool = False) -> list[dict]:
    q = select(Experiment).order_by(Experiment.composition_wt_pct)
    if ids:
        q = q.where(Experiment.id.in_(ids))
    elif not include_synthetic:
        q = q.where(Experiment.is_synthetic.is_(False))
    out = []
    for exp in db.scalars(q).all():
        ds = primary_dataset(exp)
        fs = latest_feature_set(db, ds.id) if ds else None
        if not fs or fs.n_taps < 20:
            continue
        dm = latest_drift(db, fs)
        ar = latest_anomaly(db, fs)
        anomaly_rate = None
        if ar:
            anomaly_rate = ar.report.get("robust_z_rate", None if ar.report.get("fraction_set_by_contamination", True)
                                         else ar.report.get("anomaly_fraction"))
        m = experiment_metrics(feature_rows(fs), dm.analysis if dm else None, anomaly_rate, (fs.summary or {}).get("spectral"),
                               (fs.summary or {}).get("amplitude_diagnostics"), (fs.summary or {}).get("sampling_frequency_hz"))
        out.append({"experiment_id": exp.id, "name": exp.name, "composition_wt_pct": exp.composition_wt_pct,
                    "is_synthetic": exp.is_synthetic, "feature_set_id": fs.id, "metrics": m,
                    "detection_ratio": (fs.summary or {}).get("detection_ratio"),
                    "joins_s": (fs.summary or {}).get("joins_s", [])})
    return out


@router.get("/comparison/criteria")
def criteria():
    return {"criteria": CRITERIA, "default_weights": DEFAULT_WEIGHTS}


@router.post("/comparison")
def compare(body: ComparisonRequest, db: Session = Depends(get_db)):
    exps = _collect(db, body.experiment_ids)
    if not exps:
        raise HTTPException(409, "No analysed experiments to compare. Run the analysis first.")
    res = score(exps, body.weights)
    mc = MaterialComparison(experiment_ids=[e["experiment_id"] for e in exps], weights=clean(res["weights"]), results=clean(res))
    db.add(mc)
    db.commit()
    return clean({"id": mc.id, **res})


@router.get("/comparison/latest", responses={204: {"description": "No comparison has been run yet."}})
def compare_latest(db: Session = Depends(get_db)):
    mc = db.scalars(select(MaterialComparison).order_by(MaterialComparison.created_at.desc())).first()
    if not mc:
        return Response(status_code=204)
    return clean({"id": mc.id, **mc.results})


@router.get("/reference-points")
def list_refs(db: Session = Depends(get_db)):
    return [clean({"id": r.id, "composition_wt_pct": r.composition_wt_pct, "normalized_response": r.normalized_response,
                   "citation": r.citation, "notes": r.notes}) for r in db.scalars(select(ReferencePoint)).all()]


@router.post("/reference-points", status_code=201)
def add_ref(body: ReferencePointIn, db: Session = Depends(get_db)):
    r = ReferencePoint(**body.model_dump())
    db.add(r)
    db.commit()
    return {"id": r.id}


@router.delete("/reference-points/{ref_id}", status_code=204)
def del_ref(ref_id: str, db: Session = Depends(get_db)):
    r = db.get(ReferencePoint, ref_id)
    if not r:
        raise HTTPException(404, "Reference point not found.")
    db.delete(r)
    db.commit()


@router.post("/optimization")
def optimize(body: OptimizationRequest, db: Session = Depends(get_db)):
    all_exps = [e for e in _collect(db, None) if e["composition_wt_pct"] is not None]
    exps = [e for e in all_exps if not e["metrics"].get("noise_dominated")]
    excluded = [{"name": e["name"], "composition_wt_pct": e["composition_wt_pct"],
                 "reason": "amplitude below twice the noise-only peak-to-peak"} for e in all_exps if e["metrics"].get("noise_dominated")]
    if not exps:
        raise HTTPException(409, "No analysed experiments with a composition. Run the analysis first.")
    if body.target_metric == "score":
        scored = {r["experiment_id"]: r["score"] for r in score(exps)["ranking"]}
        vals = [(e["composition_wt_pct"], scored.get(e["experiment_id"]), e["experiment_id"]) for e in exps]
    else:
        vals = [(e["composition_wt_pct"], e["metrics"].get(body.target_metric), e["experiment_id"]) for e in exps]
    groups = defaultdict(list)
    for c, v, i in vals:
        if v is not None:
            groups[c].append((v, i))
    obs = [{"composition_wt_pct": c, "value": float(np.mean([v for v, _ in g])), "n_recordings": len(g),
            "experiment_ids": [i for _, i in g]} for c, g in sorted(groups.items())]
    refs = []
    if body.use_reference_points:
        refs = [{"composition_wt_pct": r.composition_wt_pct, "normalized_response": r.normalized_response, "citation": r.citation}
                for r in db.scalars(select(ReferencePoint)).all()]
    try:
        res = run_optimization(obs, refs, body.x_min, body.x_max, body.xi)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    res["reference_points_used"] = refs
    res["excluded_experiments"] = excluded
    if excluded:
        res["limitation"] += (" Excluded because their amplitude is at the noise floor: "
                              + ", ".join(f"{x['composition_wt_pct']:g} wt%" for x in excluded) + ".")
    res["observations_detail"] = obs
    rec = OptimizationRecommendation(target_metric=body.target_metric, inputs=clean(body.model_dump() | {"observations": obs}),
                                     results=clean(res))
    db.add(rec)
    db.commit()
    return clean({"id": rec.id, "target_metric": body.target_metric, **res})


@router.get("/optimization/latest", responses={204: {"description": "No optimisation has been run yet."}})
def optimize_latest(db: Session = Depends(get_db)):
    rec = db.scalars(select(OptimizationRecommendation).order_by(OptimizationRecommendation.created_at.desc())).first()
    if not rec:
        return Response(status_code=204)
    return clean({"id": rec.id, "target_metric": rec.target_metric, **rec.results})


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    exps = db.scalars(select(Experiment).order_by(Experiment.created_at.desc())).all()
    real = [e for e in exps if not e.is_synthetic]
    n_ds = db.scalar(select(func.count()).select_from(Dataset).join(Experiment, Dataset.experiment_id == Experiment.id)
                     .where(Experiment.is_synthetic.is_(False))) or 0
    per = []
    for e in exps:
        lr = latest_results(db, e) or {}
        per.append({"id": e.id, "name": e.name, "composition_wt_pct": e.composition_wt_pct, "is_synthetic": e.is_synthetic,
                    "created_at": e.created_at.isoformat(), "n_datasets": len(e.datasets), **lr})
    analysed = [p for p in per if p.get("n_taps") and not p["is_synthetic"]]
    # Totals describe measured data only; synthetic taps are reported separately.
    total_taps = int(sum(p["n_taps"] for p in per if p.get("n_taps") and not p["is_synthetic"]))
    synthetic_taps = int(sum(p["n_taps"] for p in per if p.get("n_taps") and p["is_synthetic"]))

    def avg(key):
        vals = [p[key] for p in analysed if p.get(key) is not None]
        return float(np.mean(vals)) if vals else None

    stab = None
    if analysed:
        s = [1.0 if p.get("stability_label") == "stable" else 0.5 if p.get("stability_label") in ("settling",) else 0.0
             for p in analysed if p.get("stability_label")]
        stab = float(np.mean(s) * 100) if s else None
    noise = []
    for p in analysed:
        fs = db.get(TapFeatureSet, p["feature_set_id"])
        if fs:
            noise.append(float(np.median([f.noise_rms_v for f in fs.features])))
    anomalies = []
    for p in analysed:
        if p.get("anomaly_result_id"):
            ar = db.get(AnomalyResult, p["anomaly_result_id"])
            anomalies.append({"name": p["name"], "composition_wt_pct": p["composition_wt_pct"], "n_anomalies": ar.n_anomalies,
                              "fraction": ar.report.get("anomaly_fraction"), "robust_z_rate": ar.report.get("robust_z_rate"),
                              "fraction_set_by_contamination": ar.report.get("fraction_set_by_contamination"),
                              "categories": ar.report.get("categories")})
    return clean({
        "totals": {"experiments": len(real), "synthetic_experiments": len(exps) - len(real), "recordings": n_ds,
                   "detected_taps": total_taps, "synthetic_taps": synthetic_taps, "analysed_experiments": len(analysed)},
        "averages": {"signal_strength_vpp_v": avg("median_vpp_v"), "noise_rms_v": float(np.mean(noise)) if noise else None,
                     "abs_drift_pct": float(np.mean([abs(p["drift_pct"]) for p in analysed if p.get("drift_pct") is not None]))
                     if any(p.get("drift_pct") is not None for p in analysed) else None,
                     "stability_score_pct": stab,
                     "stability_score_definition": "Share of analysed recordings classified stable (100), settling (50) or "
                                                   "drifting/conditioning (0)."},
        "experiments": per, "anomalies": anomalies,
    })
