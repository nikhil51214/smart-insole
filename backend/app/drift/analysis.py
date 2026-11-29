"""Sensor drift quantification and model fitting.

The per-tap metric (peak-to-peak voltage by default, or voltage per unit force when a force reference
exists) is analysed over time. Three candidate models are fitted with a robust (soft-L1) loss:

    constant      V(t) = c
    linear        V(t) = a + b t
    exponential   V(t) = V_inf + A exp(-t / tau)    (A > 0: settling down, A < 0: conditioning up)

Model choice uses BIC with a required margin, because tap-to-tap residuals are autocorrelated and
information criteria otherwise favour complex models. Confidence intervals come from a moving-block
bootstrap of residuals, which respects that autocorrelation.
"""
from __future__ import annotations

import numpy as np
from scipy import optimize, stats


def binned(t: np.ndarray, v: np.ndarray, width_s: float) -> tuple[np.ndarray, np.ndarray]:
    edges = np.arange(t.min(), t.max() + width_s, width_s)
    idx = np.digitize(t, edges)
    tc, vc = [], []
    for k in np.unique(idx):
        m = idx == k
        if m.sum() >= 3:
            tc.append(float(np.median(t[m]))); vc.append(float(np.median(v[m])))
    return np.asarray(tc), np.asarray(vc)


def moving_window(t: np.ndarray, v: np.ndarray, window_s: float, step_s: float) -> dict:
    centers = np.arange(t.min() + window_s / 2, t.max() - window_s / 2 + 1e-9, step_s)
    med, mean, mad, n = [], [], [], []
    for c in centers:
        m = np.abs(t - c) <= window_s / 2
        x = v[m]
        med.append(float(np.median(x)) if len(x) else None)
        mean.append(float(np.mean(x)) if len(x) else None)
        mad.append(float(np.median(np.abs(x - np.median(x))) * 1.4826) if len(x) else None)
        n.append(int(m.sum()))
    return {"t": centers.tolist(), "median": med, "mean": mean, "robust_std": mad, "n": n,
            "window_s": window_s, "step_s": step_s}


def _block_indices(n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    starts = rng.integers(0, max(1, n - block), size=int(np.ceil(n / block)))
    return np.concatenate([np.arange(s, s + block) for s in starts])[:n]


def window_change(t: np.ndarray, v: np.ndarray, window_s: float, n_boot: int = 400, seed: int = 0) -> dict:
    """Percentage change between the first and last window medians, with a block-bootstrap CI."""
    a = v[t <= t.min() + window_s]
    b = v[t >= t.max() - window_s]
    if len(a) < 5 or len(b) < 5:
        return {"pct": None}
    pct = (np.median(b) - np.median(a)) / np.median(a) * 100
    rng = np.random.default_rng(seed)
    blk = max(5, len(a) // 10)
    boots = []
    for _ in range(n_boot):
        aa = a[_block_indices(len(a), blk, rng)]
        bb = b[_block_indices(len(b), blk, rng)]
        boots.append((np.median(bb) - np.median(aa)) / np.median(aa) * 100)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"pct": float(pct), "ci95": [float(lo), float(hi)], "first_median": float(np.median(a)),
            "last_median": float(np.median(b)), "window_s": window_s}


def theil_sen_pct_per_100s(t: np.ndarray, v: np.ndarray) -> dict:
    tb, vb = binned(t, v, max(1.0, (t.max() - t.min()) / 200))
    if len(tb) < 5:
        return {"slope_pct_per_100s": None}
    res = stats.theilslopes(vb, tb)
    ref = float(np.median(vb))
    # scipy's interval assumes independent points; bins of tap amplitudes are autocorrelated, so use a moving-block
    # bootstrap over bins instead (the scipy interval was narrower)
    rng = np.random.default_rng(0)
    blk = max(3, len(tb) // 10)
    boots = []
    for _ in range(300):
        idx = np.sort(_block_indices(len(tb), blk, rng))
        if np.ptp(tb[idx]) > 0:
            boots.append(stats.theilslopes(vb[idx], tb[idx]).slope * 1e4 / ref)
    ci = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))] if len(boots) > 50 else None
    return {"slope_v_per_s": float(res.slope), "slope_pct_per_100s": float(res.slope * 100 / ref * 100),
            "ci95_pct_per_100s": ci,
            "ci95_independent_bins_pct_per_100s": [float(res.low_slope * 1e4 / ref), float(res.high_slope * 1e4 / ref)]}


def _models(duration: float):
    return {
        "constant": (lambda p, t: np.full_like(t, p[0]), 1),
        "linear": (lambda p, t: p[0] + p[1] * t, 2),
        "exponential": (lambda p, t: p[0] + p[1] * np.exp(-t / p[2]), 3),
    }


def _fit(name: str, t: np.ndarray, v: np.ndarray, scale: float, p0=None):
    duration = float(t.max() - t.min()) or 1.0
    f, k = _models(duration)[name]
    if name == "constant":
        p0 = p0 if p0 is not None else [np.median(v)]
        bounds = (-np.inf, np.inf)
    elif name == "linear":
        p0 = p0 if p0 is not None else [np.median(v), 0.0]
        bounds = (-np.inf, np.inf)
    else:
        n = len(v)
        head, tail = np.median(v[: max(5, n // 20)]), np.median(v[-max(5, n // 10):])
        p0 = p0 if p0 is not None else [tail, head - tail, duration / 5]
        bounds = ([-np.inf, -np.inf, 0.5], [np.inf, np.inf, 20 * duration])
    res = optimize.least_squares(lambda p: f(p, t) - v, p0, loss="soft_l1", f_scale=scale, bounds=bounds, max_nfev=2000)
    return res.x, f


def _lag1(r: np.ndarray) -> float:
    r = r - r.mean()
    return float(np.sum(r[1:] * r[:-1]) / np.sum(r * r)) if np.sum(r * r) > 0 else 0.0


def fit_drift_models(t: np.ndarray, v: np.ndarray, n_boot: int = 150, seed: int = 0, bic_margin: float = 10.0) -> dict:
    t = np.asarray(t, float) - float(np.min(t))
    v = np.asarray(v, float)
    n = len(v)
    duration = float(t.max())
    scale = float(np.median(np.abs(v - np.median(v))) * 1.4826) or float(np.std(v)) or 1e-9
    fits = {}
    for name in ("constant", "linear", "exponential"):
        p, f = _fit(name, t, v, scale)
        pred = f(p, t)
        r = v - pred
        rss = float(np.sum(r ** 2))
        k = len(p)
        fits[name] = {
            "params": p.tolist(), "k": k, "rss": rss,
            "rmse": float(np.sqrt(rss / n)),
            "r2": float(1 - rss / np.sum((v - v.mean()) ** 2)) if np.sum((v - v.mean()) ** 2) > 0 else 0.0,
            "aic": float(n * np.log(rss / n) + 2 * k), "bic": float(n * np.log(rss / n) + k * np.log(n)),
            "residual_lag1_autocorr": _lag1(r),
        }
    # choose the simplest model unless a more complex one improves BIC by bic_margin
    order = ["constant", "linear", "exponential"]
    chosen = "constant"
    for name in order[1:]:
        if fits[chosen]["bic"] - fits[name]["bic"] > bic_margin:
            chosen = name
    exp = fits["exponential"]
    V_inf, A, tau = exp["params"]
    tau_identifiable = 0.5 < tau < 0.8 * duration
    out = {"models": fits, "selected_model": chosen, "selection_rule": f"lowest BIC; a more complex model must improve BIC by > {bic_margin:g}",
           "duration_s": duration, "n_taps": n, "robust_scale": scale}
    rho = fits[chosen]["residual_lag1_autocorr"]
    # AR(1) approximation; negative autocorrelation would give n_eff > n, which is capped at n
    out["effective_sample_size"] = float(min(n, n * (1 - rho) / (1 + rho))) if rho < 1 else 1.0
    # selected-model summary
    p_sel = fits[chosen]["params"]
    f_sel = _models(duration)[chosen][0]
    v0 = float(f_sel(np.array(p_sel), np.array([0.0]))[0])
    vT = float(f_sel(np.array(p_sel), np.array([duration]))[0])
    summ = {"initial_amplitude": v0, "final_amplitude_in_window": vT,
            "drift_pct_in_window": (vT - v0) / v0 * 100 if v0 else None}
    if chosen == "exponential":
        summ.update({"stabilized_amplitude": V_inf, "A": A, "tau_s": tau,
                     "direction": "settling (decrease towards a plateau)" if A > 0 else "conditioning (increase towards a plateau)",
                     "asymptotic_change_pct": (V_inf - v0) / v0 * 100 if v0 else None,
                     "tau_identifiable": bool(tau_identifiable)})
        if A != 0 and V_inf != 0 and abs(A) > 0.02 * abs(V_inf):
            summ["time_to_within_2pct_s"] = float(tau * np.log(abs(A) / (0.02 * abs(V_inf))))
        if not tau_identifiable:
            summ["tau_warning"] = ("The time constant is comparable to or longer than the observation window, so the plateau "
                                   "(stabilized amplitude) is an extrapolation and is not identifiable from this recording.")
    elif chosen == "linear":
        summ["slope_per_s"] = p_sel[1]
        summ["stabilized_amplitude"] = None
    else:
        summ["stabilized_amplitude"] = p_sel[0]
    # moving-block bootstrap of residuals for the selected model
    rng = np.random.default_rng(seed)
    pred = f_sel(np.array(p_sel), t)
    resid = v - pred
    blk = int(max(10, min(n // 10, 2 / max(1e-3, 1 - rho))))
    boots = []
    for _ in range(n_boot):
        vb = pred + resid[_block_indices(n, blk, rng)]
        try:
            pb, _ = _fit(chosen, t, vb, scale, p0=p_sel)
        except Exception:  # noqa: BLE001
            continue
        b0 = float(f_sel(pb, np.array([0.0]))[0]); bT = float(f_sel(pb, np.array([duration]))[0])
        rec = {"drift_pct_in_window": (bT - b0) / b0 * 100 if b0 else np.nan}
        if chosen == "exponential":
            rec.update({"stabilized_amplitude": pb[0], "tau_s": pb[2]})
        boots.append(rec)
    ci = {}
    if boots:
        for key in boots[0]:
            arr = np.array([b[key] for b in boots], float)
            arr = arr[np.isfinite(arr)]
            if len(arr) > 10:
                ci[key] = [float(np.percentile(arr, 2.5)), float(np.percentile(arr, 97.5))]
    summ["ci95"] = ci
    summ["bootstrap"] = {"method": "moving-block bootstrap of residuals", "block_length_taps": blk, "n_resamples": len(boots)}
    out["summary"] = summ
    return out


def stability_assessment(window_pct: dict, fit: dict, slope: dict) -> dict:
    pct = window_pct.get("pct")
    ci = window_pct.get("ci95") or [None, None]
    sel = fit["selected_model"]
    if pct is None:
        return {"label": "insufficient data", "explanation": "Not enough taps in the first or last window."}
    ci_includes_zero = ci[0] is not None and ci[0] <= 0 <= ci[1]
    if abs(pct) < 3 and (ci_includes_zero or sel == "constant"):
        label, expl = "stable", f"Change of {pct:+.1f}% between the first and last window; no significant drift."
    elif sel == "exponential" and fit["summary"].get("A", 0) > 0:
        label, expl = "settling", f"Output decreases ({pct:+.1f}%) towards a plateau, typical of initial mechanical/electrical settling."
    elif sel == "exponential":
        label, expl = "conditioning", f"Output increases ({pct:+.1f}%) towards a plateau, consistent with a conditioning (break-in) period."
    elif pct < 0:
        label, expl = "decreasing", f"Output decreases steadily ({pct:+.1f}%) with no plateau within the window."
    else:
        label, expl = "increasing", f"Output increases steadily ({pct:+.1f}%) with no plateau within the window."
    return {"label": label, "explanation": expl, "first_vs_last_ci_includes_zero": bool(ci_includes_zero)}


FORCE_LIMITATION = ("No independent applied-force reference was recorded. A change in output could be caused by a change in "
                    "sensor sensitivity or by a change in the force delivered by the tapping mechanism; these cannot be "
                    "separated with this data. Drift results describe the output of the sensor-plus-actuator system.")
FORCE_AVAILABLE_NOTE = ("A force reference was recorded, so drift is analysed on voltage per unit force (sensitivity), which "
                        "separates sensor drift from changes in applied force.")


def analyse_drift(t: np.ndarray, v: np.ndarray, baseline: np.ndarray | None = None, window_s: float = 50.0,
                  moving_window_s: float = 20.0, has_force_reference: bool = False, n_boot: int = 150) -> dict:
    t = np.asarray(t, float)
    v = np.asarray(v, float)
    ok = np.isfinite(t) & np.isfinite(v)
    t, v = t[ok], v[ok]
    if len(v) < 30:
        raise ValueError("At least 30 taps are needed for drift analysis.")
    mw = moving_window(t, v, moving_window_s, moving_window_s / 4)
    wc = window_change(t, v, window_s)
    slope = theil_sen_pct_per_100s(t, v)
    fit = fit_drift_models(t, v, n_boot=n_boot)
    res = {"moving_window": mw, "window_change": wc, "trend_slope": slope, "fit": fit,
           "stability": stability_assessment(wc, fit, slope),
           "limitation": FORCE_AVAILABLE_NOTE if has_force_reference else FORCE_LIMITATION,
           "has_force_reference": has_force_reference}
    if baseline is not None:
        b = np.asarray(baseline, float)[ok]
        bm = moving_window(t, b, moving_window_s, moving_window_s / 4)
        bs = stats.theilslopes(*binned(t, b, max(1.0, (t.max() - t.min()) / 200))[::-1]) if len(t) > 10 else None
        res["baseline_drift"] = {"moving_window": bm, "slope_v_per_s": float(bs.slope) if bs else None,
                                 "total_change_v": float(bs.slope * (t.max() - t.min())) if bs else None}
    return res
