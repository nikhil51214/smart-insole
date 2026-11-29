"""Configurable synthetic piezoelectric tapping-signal generator. Output is always labelled SYNTHETIC.

Used for software testing and for validating detection algorithms against known ground truth. It is
never a substitute for experimental measurements.
"""
from __future__ import annotations

import numpy as np

DEFAULTS = {
    "n_taps": 2000, "tap_rate_hz": 8.0, "sampling_interval_s": 0.004, "pulse_amplitude_v": 0.5,
    "release_ratio": 0.45, "pulse_width_ms": 6.0, "noise_std_v": 0.03, "drift_pct": -5.0, "drift_tau_s": 60.0,
    "drift_type": "exponential", "interference_freq_hz": 50.0, "interference_amp_v": 0.03,
    "gain_variation_pct": 3.0, "timing_jitter_ms": 2.0, "anomaly_probability": 0.005, "anomaly_amplitude_v": 2.5,
    "seed": 42, "template": None,
}


def _pulse(t: np.ndarray, width_ms: float, release_ratio: float, period: float) -> np.ndarray:
    """Press pulse (positive, asymmetric) followed by a smaller release pulse half a period later."""
    s = width_ms / 1000 / 2.355
    press = np.exp(-0.5 * (t / s) ** 2) * (1 + 0.5 * np.tanh(-t / (2 * s)))
    rel_t = t - 0.5 * period
    release = -release_ratio * np.exp(-0.5 * (rel_t / (1.6 * s)) ** 2)
    shape = press + release
    return shape / press.max()


def generate(params: dict | None = None) -> dict:
    p = {**DEFAULTS, **(params or {})}
    rng = np.random.default_rng(int(p["seed"]))
    dt = float(p["sampling_interval_s"])
    period = 1.0 / float(p["tap_rate_hz"])
    n = int(p["n_taps"])
    duration = (n + 1) * period
    N = int(duration / dt)
    t = np.arange(N) * dt
    x = np.zeros(N)
    tap_times = (np.arange(n) + 0.5) * period + rng.normal(0, p["timing_jitter_ms"] / 1000, n)
    tap_times = np.clip(tap_times, period * 0.3, duration - period * 0.7)
    rel = tap_times / duration
    if p["drift_type"] == "exponential":
        tau = float(p["drift_tau_s"])
        frac = (1 - np.exp(-tap_times / tau)) / (1 - np.exp(-duration / tau))
        drift = 1 + p["drift_pct"] / 100 * frac
    elif p["drift_type"] == "linear":
        drift = 1 + p["drift_pct"] / 100 * rel
    else:
        drift = np.ones(n)
    gains = drift * (1 + rng.normal(0, p["gain_variation_pct"] / 100, n))
    template = p.get("template")
    half = int(0.5 * period / dt)
    for k, (tk, g) in enumerate(zip(tap_times, gains)):
        i0 = int(tk / dt)
        a, b = max(0, i0 - half), min(N, i0 + 2 * half)
        local_t = t[a:b] - tk
        if template:
            tt = np.asarray(template["t_s"]); vv = np.asarray(template["v"])
            shape = np.interp(local_t, tt, vv, left=0.0, right=0.0)
        else:
            shape = _pulse(local_t, p["pulse_width_ms"], p["release_ratio"], period)
        x[a:b] += p["pulse_amplitude_v"] * g * shape
    x += rng.normal(0, p["noise_std_v"], N)
    if p["interference_amp_v"] and p["interference_freq_hz"] < 0.5 / dt:
        x += p["interference_amp_v"] * np.sin(2 * np.pi * p["interference_freq_hz"] * t + rng.uniform(0, 2 * np.pi))
    n_anom = rng.binomial(N, p["anomaly_probability"] / max(1, int(period / dt)))
    anom_idx = np.sort(rng.choice(N, size=n_anom, replace=False)) if n_anom else np.array([], int)
    x[anom_idx] += rng.choice([-1, 1], size=len(anom_idx)) * p["anomaly_amplitude_v"]
    truth = {"label": "SYNTHETIC", "tap_times_s": tap_times.tolist(), "tap_gains": gains.tolist(),
             "drift_factor": drift.tolist(), "spike_times_s": (anom_idx * dt).tolist(), "params": {k: v for k, v in p.items() if k != "template"},
             "template_source": template.get("source") if template else "parametric"}
    return {"t": t, "v": x, "truth": truth}


def evaluate_detection(true_times: list[float], detected_times: list[float], tolerance_s: float) -> dict:
    tt = np.sort(np.asarray(true_times)); dd = np.sort(np.asarray(detected_times))
    used = np.zeros(len(dd), bool)
    tp, errs = 0, []
    for x in tt:
        if not len(dd):
            break
        j = int(np.searchsorted(dd, x))
        cands = [k for k in (j - 1, j) if 0 <= k < len(dd) and not used[k]]
        if not cands:
            continue
        k = min(cands, key=lambda k: abs(dd[k] - x))
        if abs(dd[k] - x) <= tolerance_s:
            used[k] = True; tp += 1; errs.append(dd[k] - x)
    fp, fn = int((~used).sum()), int(len(tt) - tp)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"true_taps": int(len(tt)), "detected": int(len(dd)), "true_positives": tp, "false_positives": fp,
            "false_negatives": fn, "precision": prec, "recall": rec,
            "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
            "median_abs_timing_error_ms": float(np.median(np.abs(errs)) * 1e3) if errs else None,
            "tolerance_ms": tolerance_s * 1e3}


def build_template(y: np.ndarray, fs: float, peaks: np.ndarray, period_s: float, source: str) -> dict:
    """Ensemble-average pulse shape around detected peaks, normalised to unit press amplitude."""
    pre, post = int(0.5 * period_s * fs), int(1.0 * period_s * fs)
    segs = [y[p - pre : p + post] for p in peaks if p - pre >= 0 and p + post <= len(y)]
    if len(segs) < 10:
        raise ValueError("Not enough taps to build a template.")
    avg = np.median(np.vstack(segs), axis=0)
    avg = avg - np.median(avg[: pre // 2])
    peak = avg[pre] if abs(avg[pre]) > 0 else 1.0
    return {"t_s": ((np.arange(len(avg)) - pre) / fs).tolist(), "v": (avg / peak).tolist(), "source": source,
            "n_taps_averaged": len(segs)}
