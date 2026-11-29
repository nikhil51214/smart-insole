"""Unsupervised anomaly detection on per-tap features.

Three methods are available: Isolation Forest, Local Outlier Factor and a robust statistical rule
(any feature more than z_threshold robust standard deviations from its median). Scores are oriented so
that larger means more anomalous. Flags carry a category and possible causes; causes are hypotheses
that require physical inspection, never conclusions.
"""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import RobustScaler

MODEL_FEATURES = ["positive_peak_v", "negative_peak_v", "peak_to_peak_v", "pulse_width_ms", "pulse_duration_ms",
                  "energy_v2s", "pos_neg_ratio", "local_baseline_v", "noise_rms_v", "snr_db", "rise_time_ms"]
LOG_FEATURES = {"energy_v2s", "noise_rms_v"}

DEFAULT_PARAMS = {"method": "isolation_forest", "contamination": 0.01, "n_estimators": 300, "n_neighbors": 35,
                  "z_threshold": 6.0, "threshold": None, "random_state": 0, "local_window_s": 30.0}


def _rolling_median(v: np.ndarray, t: np.ndarray, window_s: float) -> np.ndarray:
    """Centred rolling median in time (taps are irregularly spaced when cycles are rejected)."""
    out = np.empty(len(v))
    j0 = j1 = 0
    half = window_s / 2
    for i in range(len(v)):
        while t[j0] < t[i] - half:
            j0 += 1
        while j1 < len(v) and t[j1] <= t[i] + half:
            j1 += 1
        out[i] = np.median(v[j0:j1])
    return out


def feature_matrix(rows: list[dict], local_window_s: float | None = None) -> tuple[np.ndarray, list[str], list[str]]:
    """Feature matrix plus the list of features excluded because they are quantised by sampling.

    With local_window_s, each feature is expressed relative to its centred rolling median over that many seconds, so a
    tap is judged against its neighbours. Without this, slow drift (up to 25% in these recordings) and a change of
    capture make whole stretches of the recording look anomalous: in the concatenated 0 wt% recording 20 of 21
    Isolation-Forest flags fell after the capture join.
    """
    cols, excluded = [], []
    for c in MODEL_FEATURES:
        vals = np.array([np.nan if r.get(c) is None else r[c] for r in rows], float)
        if np.all(np.isnan(vals)):
            continue
        finite = vals[np.isfinite(vals)]
        if len(np.unique(np.round(finite, 9))) < max(12, 0.01 * len(finite)):
            excluded.append(c)
            continue
        if c in LOG_FEATURES:
            vals = np.log10(np.clip(vals, 1e-12, None))
        if c == "pos_neg_ratio":
            vals = np.log10(np.clip(vals, 1e-3, 1e3))
        med = np.nanmedian(vals)
        vals = np.where(np.isnan(vals), med, vals)
        if local_window_s:
            t = np.array([r["t_peak_s"] for r in rows], float)
            vals = vals - _rolling_median(vals, t, float(local_window_s))
        cols.append((c, vals))
    names = [c for c, _ in cols]
    return np.column_stack([v for _, v in cols]), names, excluded


def robust_z(X: np.ndarray) -> np.ndarray:
    med = np.median(X, axis=0)
    mad = np.median(np.abs(X - med), axis=0) * 1.4826
    # floor the robust spread so that features with a very narrow core do not inflate z-scores
    mad = np.maximum(mad, 0.5 * np.std(X, axis=0)) + 1e-12
    return (X - med) / mad


def run_anomaly_detection(rows: list[dict], params: dict | None = None) -> dict:
    p = {**DEFAULT_PARAMS, **(params or {})}
    n = len(rows)
    if n < 20:
        raise ValueError("At least 20 detected taps are needed for anomaly detection.")
    X, names, excluded = feature_matrix(rows, p.get("local_window_s"))
    Z = robust_z(X)
    Xs = RobustScaler().fit_transform(X)
    method = p["method"]
    if method == "isolation_forest":
        cont = p["contamination"] if p["contamination"] == "auto" else float(p["contamination"])
        model = IsolationForest(n_estimators=int(p["n_estimators"]), contamination=cont, random_state=int(p["random_state"]))
        model.fit(Xs)
        scores = -model.score_samples(Xs)              # higher = more anomalous (≈0.5 typical, →1 anomalous)
        default_thr = -model.offset_ if cont == "auto" else float(np.quantile(scores, 1 - cont))
        score_label = "Isolation Forest anomaly score (higher = more isolated)"
    elif method == "lof":
        k = min(int(p["n_neighbors"]), n - 1)
        cont = p["contamination"] if p["contamination"] == "auto" else float(p["contamination"])
        model = LocalOutlierFactor(n_neighbors=k, contamination=cont)
        model.fit_predict(Xs)
        scores = -model.negative_outlier_factor_      # ≈1 for inliers
        default_thr = -model.offset_
        score_label = "Local Outlier Factor (≈1 inlier, larger = outlier)"
    elif method == "robust_z":
        scores = np.max(np.abs(Z), axis=1)
        default_thr = float(p["z_threshold"])
        score_label = "Maximum absolute robust z-score across features"
    else:
        raise ValueError(f"Unknown method '{method}'.")
    thr = float(p["threshold"]) if p["threshold"] is not None else float(default_thr)
    flags = scores > thr
    # contamination-independent rate: robust z-score rule with a fixed threshold on the same (local) features
    robust_rate = float(np.mean(np.max(np.abs(Z), axis=1) > float(p["z_threshold"])))
    # categorise each flagged tap from its most extreme features
    taps = []
    vpp_idx = names.index("peak_to_peak_v") if "peak_to_peak_v" in names else None
    width_idx = names.index("pulse_width_ms") if "pulse_width_ms" in names else None
    shape_idx = [names.index(c) for c in ("pos_neg_ratio", "pulse_duration_ms", "rise_time_ms") if c in names]
    base_idx = [names.index(c) for c in ("local_baseline_v", "noise_rms_v") if c in names]
    cat_counts: dict[str, int] = {}
    for i in np.where(flags)[0]:
        z = Z[i]
        order = np.argsort(-np.abs(z))[:3]
        drivers = [{"feature": names[k], "robust_z": round(float(z[k]), 2)} for k in order]
        cat = "unusual pulse shape"
        if vpp_idx is not None and abs(z[vpp_idx]) > 6 and width_idx is not None and z[width_idx] < -1:
            cat = "electrical spike"
        elif vpp_idx is not None and z[vpp_idx] > 4:
            cat = "unusually large pulse"
        elif vpp_idx is not None and z[vpp_idx] < -3:
            cat = "weak or missed pulse"
        elif base_idx and max(abs(z[k]) for k in base_idx) > 4:
            cat = "baseline or noise disturbance"
        elif shape_idx and max(abs(z[k]) for k in shape_idx) > 3:
            cat = "unusual pulse shape"
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
        taps.append({"tap_index": int(rows[i]["tap_index"]), "t_peak_s": rows[i]["t_peak_s"], "score": float(scores[i]),
                     "category": cat, "drivers": drivers, "peak_to_peak_v": rows[i]["peak_to_peak_v"]})
    taps.sort(key=lambda r: -r["score"])
    causes = {
        "electrical spike": "Electromagnetic interference, switching transients or an intermittent contact. Check cabling and grounding.",
        "unusually large pulse": "A harder or off-centre tap, or a transient. Check the tapping mechanism.",
        "weak or missed pulse": "A missed or partial tap, or a loss of contact. Inspect electrode contact and the actuator.",
        "baseline or noise disturbance": "Cable movement, triboelectric charging or a change in noise pickup.",
        "unusual pulse shape": "Change in film coupling, partial delamination or a mechanical artefact. Requires physical inspection.",
    }
    report = {
        "method": method, "score_label": score_label, "threshold": thr, "default_threshold": float(default_thr),
        "n_taps": n, "n_anomalies": int(flags.sum()), "anomaly_fraction": float(flags.mean()),
        "fraction_set_by_contamination": method in ("isolation_forest", "lof") and p["threshold"] is None
                                          and p["contamination"] != "auto",
        "robust_z_rate": robust_rate, "robust_z_threshold": float(p["z_threshold"]),
        "local_window_s": p.get("local_window_s"),
        "rate_note": ("With Isolation Forest or LOF and a fixed contamination, the flagged fraction equals the contamination "
                      "setting by construction and says nothing about the sensor. The robust z-score rate (fixed threshold) is "
                      "the contamination-independent rate to compare between recordings."),
        "categories": cat_counts,
        "possible_causes": {k: v for k, v in causes.items() if k in cat_counts},
        "caution": "Categories and causes are hypotheses inferred from feature patterns. An anomaly is not proof of a "
                   "cracked film, loose wire or any specific fault; physical inspection is required.",
        "features_used": names, "features_excluded_quantised": excluded, "top_anomalies": taps[:200],
        "score_quantiles": {q: float(np.quantile(scores, q)) for q in (0.5, 0.9, 0.99)},
    }
    return {"scores": scores.tolist(), "flags": flags.tolist(), "threshold": thr, "report": report}
