"""Wear (drift) compensation with honest, time-aware evaluation.

A compensated series is easy to make look flat: dividing a signal by a trend fitted to that same signal
always flattens it. Compensation is therefore judged on data the method did not use:

* model_gain     - the drift model is fitted on a calibration segment (the first part of the recording)
                   and its gain curve is extrapolated into a held-out segment.
* moving_reference, kalman, robust_normalization - causal (online) methods: at each tap only earlier
                   taps are used, so every tap is effectively out-of-sample.

Two properties are reported: how much of the slow drift is removed in the held-out segment, and whether
tap-to-tap variability is preserved. A method that shrinks tap-to-tap variability is removing real
variation (which may include genuine changes in applied force), not only sensor drift.
"""
from __future__ import annotations

import numpy as np
from scipy import stats

from app.drift.analysis import _block_indices, _fit, _models, binned


def _slope_pct_per_100s(t: np.ndarray, v: np.ndarray) -> float | None:
    tb, vb = binned(t, v, max(1.0, (t.max() - t.min()) / 100))
    if len(tb) < 5:
        return None
    return float(stats.theilslopes(vb, tb).slope * 1e4 / np.median(vb))


def _slope_ci(t: np.ndarray, v: np.ndarray, n_boot: int = 400, seed: int = 0) -> list[float] | None:
    """95% CI of the Theil-Sen slope (%/100 s) from a moving-block bootstrap of 100 time bins (bins are autocorrelated)."""
    tb, vb = binned(t, v, max(1.0, (t.max() - t.min()) / 100))
    if len(tb) < 10:
        return None
    rng = np.random.default_rng(seed)
    ref = float(np.median(vb))
    blk = max(3, len(tb) // 10)
    out = []
    for _ in range(n_boot):
        idx = np.sort(_block_indices(len(tb), blk, rng))
        if np.ptp(tb[idx]) <= 0:
            continue
        out.append(stats.theilslopes(vb[idx], tb[idx]).slope * 1e4 / ref)
    return [float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))] if len(out) > 50 else None


def _first_last_pct(t: np.ndarray, v: np.ndarray, w: float) -> float | None:
    a, b = v[t <= t.min() + w], v[t >= t.max() - w]
    if len(a) < 5 or len(b) < 5:
        return None
    return float((np.median(b) - np.median(a)) / np.median(a) * 100)


def _variability(v: np.ndarray) -> dict:
    mean = float(np.mean(v))
    med = float(np.median(v))
    return {"cv_pct": float(np.std(v) / mean * 100) if mean else None,
            "robust_cv_pct": float(np.median(np.abs(v - med)) * 1.4826 / med * 100) if med else None,
            "tap_to_tap_cv_pct": float(np.std(np.diff(v)) / np.sqrt(2) / mean * 100) if mean else None}


def _causal_rolling_median(t: np.ndarray, v: np.ndarray, window_s: float, min_n: int = 10) -> np.ndarray:
    out = np.full(len(v), np.nan)
    j0 = 0
    for i in range(len(v)):
        while t[j0] < t[i] - window_s:
            j0 += 1
        if i - j0 >= min_n:
            out[i] = np.median(v[j0:i])
    first = np.where(np.isfinite(out))[0]
    if len(first):
        out[: first[0]] = out[first[0]]
    else:
        out[:] = np.median(v)
    return out


def _causal_rolling_mad(t: np.ndarray, v: np.ndarray, med: np.ndarray, window_s: float) -> np.ndarray:
    out = np.empty(len(v))
    j0 = 0
    for i in range(len(v)):
        while t[j0] < t[i] - window_s:
            j0 += 1
        seg = v[j0:i] if i - j0 >= 10 else v[: max(10, i)]
        out[i] = np.median(np.abs(seg - np.median(seg))) * 1.4826 or 1e-9
    return out


def kalman_local_level(y: np.ndarray, q: float, r: float) -> tuple[np.ndarray, np.ndarray, float]:
    """One-step-ahead predicted state (causal) and innovations for a random-walk-plus-noise model."""
    n = len(y)
    x, P = y[0], r
    pred = np.empty(n)
    innov = np.empty(n)
    ll = 0.0
    for k in range(n):
        P_pred = P + q
        pred[k] = x
        e = y[k] - x
        S = P_pred + r
        innov[k] = e / np.sqrt(S)
        ll += -0.5 * (np.log(2 * np.pi * S) + e * e / S)
        K = P_pred / S
        x = x + K * e
        P = (1 - K) * P_pred
    return pred, innov, ll


def _kalman_fit(y: np.ndarray, fit_mask: np.ndarray | None = None) -> dict:
    """Estimate measurement noise r from tap-to-tap differences; choose q by maximum innovation likelihood.

    Both are estimated on `fit_mask` (the calibration segment) only, then the filter runs over the whole series, so
    no held-out tap influences the parameters.
    """
    yf = y if fit_mask is None else y[fit_mask]
    d = np.diff(yf)
    r = float((np.median(np.abs(d - np.median(d))) * 1.4826) ** 2 / 2) or 1e-6
    grid = r * np.logspace(-8, -1, 36)
    best = max(grid, key=lambda q: kalman_local_level(yf, q, r)[2])
    pred, innov, ll = kalman_local_level(y, best, r)
    lag1 = float(np.corrcoef(innov[1:], innov[:-1])[0, 1])
    sk, ku = float(stats.skew(innov)), float(stats.kurtosis(innov))
    ok = abs(lag1) < 0.2 and abs(sk) < 1 and abs(ku) < 3
    return {"q": float(best), "r": r, "pred": pred, "innovation_lag1": lag1, "innovation_skew": sk,
            "innovation_excess_kurtosis": ku, "assumptions_reasonable": bool(ok)}


def compensate(t: np.ndarray, v: np.ndarray, method: str = "model_gain", model: str | None = None,
               calibration_fraction: float = 0.5, window_s: float = 30.0, reference: str = "initial",
               compare_window_s: float = 50.0) -> dict:
    t = np.asarray(t, float) - float(np.min(t))
    v = np.asarray(v, float)
    n = len(v)
    if n < 40:
        raise ValueError("At least 40 taps are needed for compensation.")
    split_t = float(t.max() * calibration_fraction)
    cal, hold = t <= split_t, t > split_t
    info: dict = {"method": method, "calibration_fraction": calibration_fraction}
    if method == "model_gain":
        model = model or "exponential"
        scale = float(np.median(np.abs(v - np.median(v))) * 1.4826) or 1e-9
        p_cal, f = _fit(model, t[cal], v[cal], scale)
        trend_cal = f(p_cal, t)              # calibration-only fit, extrapolated into held-out data
        p_all, _ = _fit(model, t, v, scale)
        trend_all = f(p_all, t)              # in-sample fit, for display only
        ref = float(trend_cal[0]) if reference == "initial" else float(np.median(trend_cal[cal]))
        gain = trend_cal / ref
        comp = v / gain
        info.update({"model": model, "calibration_params": p_cal.tolist(), "reference_amplitude": ref,
                     "note": "Gain curve fitted on the calibration segment only and extrapolated into the held-out segment."})
        trend_display = trend_all
    elif method == "moving_reference":
        ref_series = _causal_rolling_median(t, v, window_s)
        ref = float(np.median(v[t <= min(t.max(), window_s)]))
        gain = ref_series / ref
        comp = v / gain
        trend_display = ref_series
        info.update({"window_s": window_s, "reference_amplitude": ref,
                     "note": "Causal rolling median of the preceding window is used as the moving reference."})
    elif method == "kalman":
        y = np.log(np.clip(v, 1e-9, None))
        kf = _kalman_fit(y, cal)
        ref_log = float(np.median(y[t <= min(t.max(), window_s)]))
        comp = np.exp(y - (kf["pred"] - ref_log))
        gain = np.exp(kf["pred"] - ref_log)
        trend_display = np.exp(kf["pred"])
        info.update({"q": kf["q"], "r": kf["r"], "innovation_lag1_autocorr": kf["innovation_lag1"],
                     "innovation_skew": kf["innovation_skew"], "innovation_excess_kurtosis": kf["innovation_excess_kurtosis"],
                     "assumptions_reasonable": kf["assumptions_reasonable"],
                     "note": "Local-level Kalman filter on log amplitude (multiplicative gain as a random walk); "
                             "one-step-ahead (causal) gain estimate; r and q estimated on the calibration segment only."})
        if not kf["assumptions_reasonable"]:
            info["assumption_warning"] = ("Innovations are autocorrelated or non-Gaussian, so the random-walk-plus-white-noise "
                                          "assumptions are only approximately met. Interpret the Kalman result with caution.")
    elif method == "robust_normalization":
        med = _causal_rolling_median(t, v, window_s)
        mad = _causal_rolling_mad(t, v, med, window_s)
        ref_med, ref_mad = float(np.median(v[t <= window_s])), float(np.median(np.abs(v[t <= window_s] - np.median(v[t <= window_s]))) * 1.4826)
        z = (v - med) / mad
        comp = ref_med + z * ref_mad        # rescaled to the initial window so units stay in volts
        gain = med / ref_med
        trend_display = med
        info.update({"window_s": window_s, "note": "Causal rolling median and MAD normalization, rescaled to the first window. "
                                                   "This also equalises spread, so tap-to-tap variability is changed by design."})
    else:
        raise ValueError(f"Unknown compensation method '{method}'.")

    def block(mask):
        tt, vb, vc = t[mask], v[mask], comp[mask]
        w = min(compare_window_s, (tt.max() - tt.min()) / 3) if len(tt) > 2 else compare_window_s
        return {
            "n_taps": int(mask.sum()),
            "before": {**_variability(vb), "first_last_pct": _first_last_pct(tt, vb, w), "slope_pct_per_100s": _slope_pct_per_100s(tt, vb),
                       "slope_ci95_pct_per_100s": _slope_ci(tt, vb)},
            "after": {**_variability(vc), "first_last_pct": _first_last_pct(tt, vc, w), "slope_pct_per_100s": _slope_pct_per_100s(tt, vc)},
            "compare_window_s": w,
        }

    full, held = block(np.ones(n, bool)), block(hold)
    # verdict, based on held-out data
    hb, ha = held["before"], held["after"]
    full_drift = abs(full["before"]["first_last_pct"] or 0)
    drift_b = abs(hb["slope_pct_per_100s"] or 0)
    drift_a = abs(ha["slope_pct_per_100s"] or 0)
    t2t_ratio = (ha["tap_to_tap_cv_pct"] / hb["tap_to_tap_cv_pct"]) if hb["tap_to_tap_cv_pct"] else None
    reduction = (1 - drift_a / drift_b) * 100 if drift_b > 0 else None
    causal = method in ("moving_reference", "kalman", "robust_normalization")
    ci_b = hb.get("slope_ci95_pct_per_100s")
    held_drift_significant = bool(ci_b and (ci_b[0] > 0 or ci_b[1] < 0))
    if full_drift < 2:
        verdict, improves = ("Drift over the recording is below 2%, so compensation is not needed. Any flattening shown is "
                             "cosmetic and should not be reported as an improvement."), False
    elif not held_drift_significant:
        verdict, improves = ("The uncompensated held-out segment has no statistically significant drift trend (95% CI of the slope "
                             f"{ci_b[0]:+.1f} to {ci_b[1]:+.1f} %/100 s), so there is nothing to compensate there and the held-out "
                             "test cannot show whether the method works." if ci_b else
                             "Too few taps in the held-out segment to test for drift."), None
    elif causal:
        verdict, improves = (f"The held-out drift trend changed from {hb['slope_pct_per_100s']:+.1f} to {ha['slope_pct_per_100s']:+.1f} "
                             "%/100 s, but this method divides each tap by a reference built from the taps just before it, so it "
                             "removes any slow change by construction. In a synthetic test it removed a genuine 10% drop in "
                             "applied force just as completely. Flattening is therefore not evidence that sensor drift was "
                             "corrected; that needs an independent force reference or a known-drift test."), None
    elif reduction is not None and reduction >= 50 and t2t_ratio is not None and 0.8 <= t2t_ratio <= 1.25:
        verdict, improves = (f"A gain curve fitted only on the calibration segment and extrapolated forward reduced the held-out "
                             f"drift trend from {hb['slope_pct_per_100s']:+.1f} to {ha['slope_pct_per_100s']:+.1f} %/100 s "
                             f"({reduction:.0f}% reduction) with tap-to-tap variability preserved (ratio {t2t_ratio:.2f}). The "
                             "drift model generalises to data it did not see. Without a force reference this still cannot "
                             "separate sensor drift from a change in applied force."), True
    elif t2t_ratio is not None and t2t_ratio < 0.8:
        verdict, improves = (f"Tap-to-tap variability shrank to {t2t_ratio:.0%} of its original value: the method is removing "
                             "short-term variation, which may include genuine force changes. Not an acceptable compensation."), False
    elif reduction is not None and reduction > 0:
        verdict, improves = (f"Held-out drift trend reduced by only {reduction:.0f}%. The drift model does not extrapolate "
                             "reliably beyond the calibration segment."), False
    else:
        verdict, improves = ("No reduction of the drift trend on held-out data. The calibration-segment model does not generalise.", False)
    metrics = {"full_recording": full, "held_out": held, "held_out_starts_at_s": split_t,
               "drift_trend_reduction_pct_held_out": reduction, "tap_to_tap_variability_ratio_held_out": t2t_ratio,
               "improves_stability": improves, "verdict": verdict, "info": info,
               "held_out_drift_significant": held_drift_significant,
               "validation_level": ("trend removal by construction (not a test)" if causal else "extrapolation to held-out data"),
               "baseline_comparison": {"no_compensation": hb, "description": "Baseline is the uncompensated held-out signal."}}
    stride = max(1, n // 4000)
    series = {"t": t[::stride].tolist(), "raw": v[::stride].tolist(), "compensated": comp[::stride].tolist(),
              "trend": np.asarray(trend_display)[::stride].tolist(), "gain": np.asarray(gain)[::stride].tolist(),
              "held_out_start_s": split_t}
    return {"metrics": metrics, "series": series}
