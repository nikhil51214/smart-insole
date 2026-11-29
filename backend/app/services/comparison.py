"""Transparent weighted scoring for material comparison.

Each criterion is computed per experiment, min-max normalised across the compared experiments
(direction-aware: higher is better for signal strength, lower is better for noise, drift and
variability) and combined with user-adjustable weights that are re-normalised to sum to one.
"""
from __future__ import annotations

import numpy as np

CRITERIA = {
    "signal_strength": {"metric": "median_peak_to_peak_v", "higher_is_better": True,
                        "description": "Median per-tap peak-to-peak voltage."},
    "signal_stability": {"metric": "abs_drift_pct", "higher_is_better": False,
                         "description": "Absolute % change between the first and last 50 s of taps."},
    "low_noise": {"metric": "median_noise_rms_v", "higher_is_better": False,
                  "description": "Median local noise RMS between taps (after mains filtering)."},
    "low_drift": {"metric": "abs_trend_pct_per_100s", "higher_is_better": False,
                  "description": "Absolute robust (Theil-Sen) trend slope in % per 100 s."},
    "repeatability": {"metric": "repeatability_cv_pct", "higher_is_better": False,
                      "description": "Tap-to-tap coefficient of variation (std of successive differences / sqrt 2 / mean), "
                                     "after removing the share explained by the sampling phase of the peak."},
}
DEFAULT_WEIGHTS = {"signal_strength": 0.3, "signal_stability": 0.2, "low_noise": 0.2, "low_drift": 0.15, "repeatability": 0.15}


def experiment_metrics(rows: list[dict], drift: dict | None, anomaly_fraction: float | None, snr: dict | None,
                       diag: dict | None = None, fs_hz: float | None = None) -> dict:
    vpp = np.array([r["peak_to_peak_v"] for r in rows])
    pos = np.array([r["positive_peak_v"] for r in rows])
    neg = np.array([r["negative_peak_v"] for r in rows])
    en = np.array([r["energy_v2s"] for r in rows])
    noise = np.array([r["noise_rms_v"] for r in rows])
    snr_tap = np.array([r["snr_db"] for r in rows if r["snr_db"] is not None])
    out = {
        "n_taps": len(rows),
        "mean_positive_peak_v": float(pos.mean()), "mean_negative_peak_v": float(neg.mean()),
        "median_peak_to_peak_v": float(np.median(vpp)), "mean_peak_to_peak_v": float(vpp.mean()),
        "median_energy_v2s": float(np.median(en)), "median_noise_rms_v": float(np.median(noise)),
        "median_tap_snr_db": float(np.median(snr_tap)) if len(snr_tap) else None,
        "tap_to_tap_cv_pct": float(np.std(np.diff(vpp)) / np.sqrt(2) / vpp.mean() * 100),
        "anomaly_fraction": anomaly_fraction,
        "sampling_interval_ms": 1000.0 / fs_hz if fs_hz else None,
    }
    out["median_positive_peak_v"] = float(np.median(pos))
    out["median_negative_peak_v"] = float(np.median(neg))
    # per-tap spread for the comparison bar charts: interquartile range (25th and 75th percentiles of the tap values)
    spread = {"median_peak_to_peak_v": vpp, "median_positive_peak_v": pos, "median_negative_peak_v": neg,
              "median_energy_v2s": en, "median_noise_rms_v": noise, "median_tap_snr_db": snr_tap}
    for k, arr in spread.items():
        q25, q75 = (float(x) for x in np.percentile(arr, [25, 75])) if len(arr) else (None, None)
        out[f"{k}_q25"], out[f"{k}_q75"] = q25, q75
    diag = diag or {}
    out["repeatability_cv_pct"] = diag.get("tap_to_tap_cv_phase_corrected_pct", out["tap_to_tap_cv_pct"])
    for k in ("null_vpp_v", "vpp_to_noise_floor_ratio", "noise_dominated", "sampling_phase_r2", "adc_step_v",
              "noise_rms_in_adc_steps", "median_vpp_in_adc_steps"):
        out[k] = diag.get(k)
    if drift:
        wc = drift.get("window_change", {})
        out["drift_pct"] = wc.get("pct")
        ci = wc.get("ci95") or [None, None]
        out["drift_pct_ci_lo"], out["drift_pct_ci_hi"] = ci[0], ci[1]
        out["abs_drift_pct"] = abs(wc["pct"]) if wc.get("pct") is not None else None
        sl = drift.get("trend_slope", {}).get("slope_pct_per_100s")
        out["trend_pct_per_100s"] = sl
        out["abs_trend_pct_per_100s"] = abs(sl) if sl is not None else None
        out["stability_label"] = drift.get("stability", {}).get("label")
    if snr:
        out["spectral_snr_db"] = snr.get("raw", {}).get("snr_db")
        out["spectral_sir_db"] = snr.get("raw", {}).get("sir_db")
    return out


def score(experiments: list[dict], weights: dict | None = None) -> dict:
    # recordings whose amplitude is at the noise floor cannot be ranked on amplitude, drift or repeatability
    unranked = [{**e, "reason": "Amplitude is less than twice the noise-only peak-to-peak; amplitude-based criteria are not measurable."}
                for e in experiments if e["metrics"].get("noise_dominated")]
    experiments = [e for e in experiments if not e["metrics"].get("noise_dominated")]
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    w = {k: max(0.0, float(v)) for k, v in w.items() if k in CRITERIA}
    total = sum(w.values()) or 1.0
    w = {k: v / total for k, v in w.items()}
    rows = []
    norm: dict[str, list] = {}
    for crit, spec in CRITERIA.items():
        vals = np.array([e["metrics"].get(spec["metric"]) if e["metrics"].get(spec["metric"]) is not None else np.nan
                         for e in experiments], float)
        finite = vals[np.isfinite(vals)]
        if len(finite) == 0:
            norm[crit] = [None] * len(experiments)
            continue
        lo, hi = finite.min(), finite.max()
        if hi - lo < 1e-15:
            n = np.where(np.isfinite(vals), 1.0, np.nan)
        else:
            n = (vals - lo) / (hi - lo)
            if not spec["higher_is_better"]:
                n = 1 - n
        norm[crit] = [None if not np.isfinite(x) else float(x) for x in n]
    for i, e in enumerate(experiments):
        parts = {c: norm[c][i] for c in CRITERIA}
        used = {c: w[c] for c in CRITERIA if parts[c] is not None}
        tot = sum(used.values()) or 1.0
        s = sum(parts[c] * used[c] for c in used) / tot
        rows.append({**e, "normalized": parts, "contributions": {c: (parts[c] * used[c] / tot if parts[c] is not None else None) for c in CRITERIA},
                     "score": float(s)})
    rows.sort(key=lambda r: -r["score"])
    for rank, r in enumerate(rows, 1):
        r["rank"] = rank
    comps = {r.get("composition_wt_pct") for r in rows}
    warnings = []
    if unranked:
        warnings.append("Not ranked: " + ", ".join(u["name"] for u in unranked) + ". Their per-tap amplitude is less than twice "
                        "the peak-to-peak of noise alone, so signal strength, drift and repeatability cannot be measured.")
    dts = {round(r["metrics"]["sampling_interval_ms"], 3) for r in rows + unranked if r["metrics"].get("sampling_interval_ms")}
    if len(dts) > 1:
        warnings.append("Recordings use different sampling intervals (" + ", ".join(f"{d:g} ms" for d in sorted(dts)) + "). Pulses "
                        "are only one or two samples wide, so peak amplitude depends on the sampling interval and the "
                        "comparison is not like-for-like.")
    steps = {round(r["metrics"]["adc_step_v"] * 1e3, 1) for r in rows + unranked if r["metrics"].get("adc_step_v")}
    coarse = [r["name"] for r in rows + unranked if (r["metrics"].get("noise_rms_in_adc_steps") or 99) < 1.5]
    if len(steps) > 1 or coarse:
        warnings.append("Oscilloscope vertical resolution differs between recordings (ADC steps of "
                        + ", ".join(f"{s_:g} mV" for s_ in sorted(steps)) + ")"
                        + (f", and the noise of {', '.join(coarse)} is below 1.5 steps, so their noise values are mostly "
                           "quantisation set by the volts-per-division setting. The low-noise criterion is therefore not a "
                           "material property for these recordings." if coarse else "."))
    warnings.append("Signal stability and low drift both measure drift, so together they carry the drift weight twice.")
    per_comp = {}
    for r in rows:
        per_comp.setdefault(r.get("composition_wt_pct"), 0)
        per_comp[r.get("composition_wt_pct")] += 1
    single = all(v == 1 for v in per_comp.values())
    return {"weights": w, "criteria": CRITERIA, "ranking": rows,
            "methodology": ("Each criterion is min-max normalised across the compared experiments (0 = worst, 1 = best, "
                            "direction-aware) and combined as a weighted sum; weights are re-normalised to sum to 1. "
                            "Scores are relative to this comparison set only."),
            "caution": ("Only one recording per composition is available, so differences include sample-to-sample and "
                        "recording-to-recording variation. The ranking describes these recordings and does not establish "
                        "a scientifically optimal composition.") if single else
                       ("Scores are relative to the compared recordings. Replicates per composition improve confidence."),
            "n_compositions": len(comps), "warnings": warnings, "unranked": unranked}
