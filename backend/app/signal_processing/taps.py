"""Automatic tap (pulse) detection and per-tap feature extraction.

Detection: robust (MAD-based) noise estimate, optionally adaptive over time; peak detection with a
height threshold of k·sigma, a minimum peak distance tied to the tap period and a prominence floor;
hysteresis (high/low thresholds) defines the start and end of each pulse.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal
from scipy.stats import norm

from app.signal_processing.spectral import estimate_tap_rate

FEATURE_COLUMNS = [
    "tap_index", "t_peak_s", "positive_peak_v", "negative_peak_v", "peak_to_peak_v", "rise_time_ms",
    "pulse_width_ms", "pulse_duration_ms", "energy_v2s", "area_vs", "pos_neg_ratio", "local_baseline_v",
    "noise_rms_v", "snr_db",
]

FEATURE_DEFINITIONS = {
    "positive_peak_v": "Maximum within the tap cycle (press and release pulses) minus the local baseline.",
    "negative_peak_v": "Minimum within the tap cycle minus the local baseline (negative number).",
    "peak_to_peak_v": "Maximum minus minimum within the tap cycle window [peak - 0.3T, peak + 0.7T], T = tap period.",
    "rise_time_ms": "10% to 90% rise of the main lobe (linear interpolation between samples).",
    "pulse_width_ms": "Full width at half maximum of the main lobe.",
    "pulse_duration_ms": "Time between hysteresis start (|x| rises above the low threshold) and end (|x| stays below it).",
    "energy_v2s": "Integral of (x - baseline)^2 over samples of the tap cycle above the low (hysteresis) threshold.",
    "area_vs": "Integral of |x - baseline| over samples of the tap cycle above the low (hysteresis) threshold.",
    "pos_neg_ratio": "Positive peak divided by the magnitude of the negative peak.",
    "local_baseline_v": "Median of the quiet interval preceding the pulse.",
    "noise_rms_v": "Robust standard deviation (1.4826 x MAD) of the quiet interval preceding the pulse.",
    "snr_db": "20 log10(|main peak| / local noise RMS).",
}

DEFAULT_PARAMS = {
    "mode": "auto",                # auto | threshold | periodic
    "polarity": "auto",            # auto | positive | negative
    "accept_k": 3.0,               # periodic mode: minimum peak height (sigma) to accept a cycle
    "accept_false_rate": 0.01,     # periodic mode: target probability that a noise-only cycle is accepted
    "threshold_k": 5.0,            # high threshold, multiples of robust noise sigma
    "hysteresis_low_k": 2.0,       # low threshold for pulse boundaries
    "prominence_k": 4.0,
    "threshold_mode": "adaptive",  # adaptive | global
    "adaptive_window_s": 10.0,
    "min_distance_ms": None,       # None = 55% of the estimated tap period
    "tap_rate_hz": None,           # None = estimate from signal
    "max_pulse_ms": None,          # None = 60% of tap period
    "edge_guard_s": 0.5,           # ignore taps this close to the window edges (filter edge transients)
}


@dataclass
class TapDetection:
    peaks: np.ndarray
    starts: np.ndarray
    ends: np.ndarray
    polarity: str
    sigma: np.ndarray
    tap_rate_hz: float | None
    params: dict


def robust_sigma(x: np.ndarray) -> float:
    med = np.median(x)
    return float(np.median(np.abs(x - med)) * 1.4826) or float(np.std(x)) or 1e-12


def noise_profile(y: np.ndarray, fs: float, mode: str, window_s: float) -> np.ndarray:
    if mode == "global":
        return np.full(len(y), robust_sigma(y))
    n = max(int(window_s * fs), 64)
    centers, sig = [], []
    for a in range(0, len(y), n):
        seg = y[a : a + n]
        if len(seg) < 16:
            continue
        centers.append(a + len(seg) / 2)
        sig.append(robust_sigma(seg))
    if len(sig) == 1:
        return np.full(len(y), sig[0])
    return np.interp(np.arange(len(y)), centers, sig)


def _choose_polarity(y: np.ndarray, fs: float, period: float | None) -> str:
    """Compare typical per-cycle maxima and minima (robust to isolated spikes)."""
    n = int((period or 0.125) * fs)
    m = len(y) // n
    if m < 4:
        return "positive" if np.percentile(y, 99.9) >= -np.percentile(y, 0.1) else "negative"
    blocks = y[: m * n].reshape(m, n) - np.median(y)
    return "positive" if np.median(blocks.max(1)) >= np.median(-blocks.min(1)) else "negative"


def null_accept_k(window_samples: int, false_rate: float) -> float:
    """Threshold (in sigma) that the maximum of `window_samples` independent Gaussian noise samples exceeds with
    probability `false_rate`. A fixed 3-sigma rule accepts about 8% of noise-only windows of 62 samples, so weak
    recordings would contain many 'taps' that are noise maxima."""
    n = max(1, int(window_samples))
    per_sample = 1 - (1 - false_rate) ** (1 / n)
    return float(norm.isf(per_sample))


def _periodic_peaks(x: np.ndarray, fs: float, period: float, sigma: np.ndarray, accept_k: float) -> tuple[np.ndarray, int]:
    """Phase-locked search: one candidate (window maximum) per expected tap period.

    The predicted position of each tap is the previous accepted peak plus one period, so slow changes in
    tap rate are tracked. A candidate is accepted when it exceeds accept_k times the local noise sigma.
    """
    T = period * fs
    half = 0.5 * T
    first = int(np.argmax(x[: int(2 * T)]))
    peaks, rejected = [], 0
    centre = float(first)
    while centre < len(x):
        a, b = int(max(0, centre - half)), int(min(len(x), centre + half))
        if b - a < 3:
            break
        k = a + int(np.argmax(x[a:b]))
        if x[k] > accept_k * sigma[k]:
            peaks.append(k)
            centre = k + T
        else:
            rejected += 1
            centre += T
    return np.asarray(peaks, int), rejected


def detect_taps(y: np.ndarray, fs: float, params: dict | None = None) -> TapDetection:
    p = {**DEFAULT_PARAMS, **(params or {})}
    rate = p["tap_rate_hz"] or estimate_tap_rate(y, fs)
    period = 1.0 / rate if rate else None
    sigma = noise_profile(y, fs, p["threshold_mode"], float(p["adaptive_window_s"]))
    pol = p["polarity"] if p["polarity"] != "auto" else _choose_polarity(y, fs, period)
    x = (y - np.median(y)) if pol == "positive" else -(y - np.median(y))
    min_dist_ms = p["min_distance_ms"] or (0.55 * period * 1000 if period else 50.0)
    dist = max(1, int(min_dist_ms / 1000 * fs))
    peaks, _ = signal.find_peaks(x, height=float(p["threshold_k"]) * sigma, distance=dist,
                                 prominence=float(p["prominence_k"]) * float(np.median(sigma)))
    mode_used, rejected = "threshold", 0
    expected = len(y) / fs * rate if rate else None
    if p["mode"] == "periodic" or (p["mode"] == "auto" and period and expected and len(peaks) < 0.8 * expected):
        k_null = null_accept_k(int(period * fs), float(p.get("accept_false_rate") or 1.0))
        accept_k_used = max(float(p["accept_k"]), k_null)
        peaks, rejected = _periodic_peaks(x, fs, period, sigma, accept_k_used)
        mode_used = "periodic"
        p = {**p, "accept_k_used": accept_k_used}
    max_pulse_ms = p["max_pulse_ms"] or (0.6 * period * 1000 if period else 80.0)
    max_half = max(2, int(max_pulse_ms / 1000 * fs))
    low = float(p["hysteresis_low_k"]) * sigma
    absy = np.abs(y - np.median(y))
    starts, ends = np.empty(len(peaks), int), np.empty(len(peaks), int)
    quiet = 2
    for j, pk in enumerate(peaks):
        a = pk
        lim = max(0, pk - max_half // 2)
        while a > lim and absy[a - 1] > low[a - 1]:
            a -= 1
        b = pk
        lim_b = min(len(y) - 1, pk + max_half)
        run = 0
        while b < lim_b:
            b += 1
            run = run + 1 if absy[b] <= low[b] else 0
            if run >= quiet:
                b -= quiet - 1
                break
        starts[j], ends[j] = a, b
    for j in range(len(peaks) - 1):
        if ends[j] >= starts[j + 1]:
            ends[j] = max(peaks[j] + 1, starts[j + 1] - 1)
    return TapDetection(peaks=peaks, starts=starts, ends=ends, polarity=pol, sigma=sigma, tap_rate_hz=rate,
                        params={**p, "polarity_used": pol, "mode_used": mode_used, "rejected_cycles": rejected,
                                "min_distance_ms_used": min_dist_ms, "max_pulse_ms_used": max_pulse_ms,
                                "tap_rate_hz_used": rate})


def _crossing(seg: np.ndarray, level: float, rising: bool) -> float | None:
    """Fractional index where seg crosses level (first occurrence in the given direction)."""
    for i in range(1, len(seg)):
        a, b = seg[i - 1], seg[i]
        if (rising and a < level <= b) or (not rising and a > level >= b):
            return i - 1 + (level - a) / (b - a) if b != a else float(i)
    return None


def extract_features(y: np.ndarray, fs: float, det: TapDetection) -> list[dict]:
    dt = 1.0 / fs
    rows = []
    peaks, starts, ends = det.peaks, det.starts, det.ends
    sign = 1.0 if det.polarity == "positive" else -1.0
    gsig = float(np.median(det.sigma))
    period_n = int(fs / det.tap_rate_hz) if det.tap_rate_hz else int(0.125 * fs)
    low_k = float(det.params.get("hysteresis_low_k", 2.0))
    for j, pk in enumerate(peaks):
        # skip taps whose cycle window is cut off by the start or end of the recording
        guard = int(float(det.params.get("edge_guard_s", 0.5)) * fs)
        if pk - int(0.3 * period_n) < guard or pk + int(0.7 * period_n) > len(y) - guard:
            continue
        a, b = int(starts[j]), int(ends[j])
        prev_end = int(ends[j - 1]) + 1 if j > 0 else max(0, a - int(0.06 * fs))
        qa = max(prev_end, a - int(0.06 * fs))
        quiet = y[qa:a]
        if len(quiet) >= 4:
            base = float(np.median(quiet))
            noise = float(np.median(np.abs(quiet - base)) * 1.4826) or gsig
        else:
            base, noise = float(np.median(y[max(0, a - 10) : a + 1])), gsig
        # tap-cycle window: press pulse plus the release pulse that follows it
        ca = max(0, pk - int(0.3 * period_n))
        cb = min(len(y), pk + int(0.7 * period_n))
        if j + 1 < len(peaks):
            cb = min(cb, int(peaks[j + 1]) - int(0.3 * period_n))
        if j > 0:
            ca = max(ca, int(peaks[j - 1]) + int(0.7 * period_n))
        ca = min(ca, a)
        cb = max(cb, b + 1)
        cyc = y[ca:cb] - base
        pos, neg = float(cyc.max()), float(cyc.min())
        active = np.abs(cyc) > low_k * noise
        energy = float(np.sum(cyc[active] ** 2) * dt)
        area = float(np.sum(np.abs(cyc[active])) * dt)
        seg = y[a : b + 1] - base
        main = sign * seg
        pk_rel = pk - a
        main_peak = float(main[pk_rel])
        lead = main[: pk_rel + 1]
        r10 = _crossing(lead, 0.1 * main_peak, True)
        r90 = _crossing(lead, 0.9 * main_peak, True)
        rise = (r90 - r10) * dt * 1e3 if r10 is not None and r90 is not None and r90 >= r10 else None
        half = 0.5 * main_peak
        left = _crossing(lead, half, True)
        right_rel = _crossing(main[pk_rel:], half, False)
        width = ((pk_rel + right_rel) - left) * dt * 1e3 if left is not None and right_rel is not None else None
        rows.append({
            "tap_index": len(rows), "t_peak_s": float(pk * dt), "positive_peak_v": pos, "negative_peak_v": neg,
            "peak_to_peak_v": pos - neg, "rise_time_ms": rise, "pulse_width_ms": width,
            "pulse_duration_ms": float((b - a + 1) * dt * 1e3), "energy_v2s": energy, "area_vs": area,
            "pos_neg_ratio": float(pos / abs(neg)) if neg < 0 else None, "local_baseline_v": base,
            "noise_rms_v": noise,
            "snr_db": float(20 * np.log10(abs(main_peak) / noise)) if noise > 0 and main_peak > 0 else None,
        })
    return rows


def _detrend_taps(v: np.ndarray, n: int = 41) -> np.ndarray:
    k = min(n, max(3, (len(v) // 2) * 2 - 1))
    pad = np.pad(v, k // 2, mode="edge")
    return v - np.convolve(pad, np.ones(k) / k, mode="valid")


def adc_step(raw: np.ndarray) -> float | None:
    """Vertical quantisation step of the recorder (median spacing of distinct raw values)."""
    u = np.unique(np.round(np.asarray(raw, float), 9))
    d = np.diff(u)
    d = d[d > 0]
    return float(np.median(d)) if len(d) else None


def amplitude_diagnostics(y: np.ndarray, fs: float, rows: list[dict], det: TapDetection, seed: int = 0,
                          raw: np.ndarray | None = None) -> dict:
    """Checks on what the per-tap peak-to-peak voltage actually measures.

    * Noise floor: the peak-to-peak of a window of pure noise is several sigma (about 4 sigma for 31 samples), so
      Vpp is biased upwards and, for weak films, mostly measures noise. The null value is simulated with the
      recording's median local noise and the same window length.
    * Sampling phase: pulses only 1 to 2 samples wide are captured at a different point of their peak on every tap.
      The share of (detrended) tap-to-tap variance explained by the sub-sample peak position is reported, and a
      phase-corrected tap-to-tap CV removes that share.
    """
    out: dict = {}
    if len(rows) < 30 or not det.tap_rate_hz:
        return out
    rng = np.random.default_rng(seed)
    n_win = int(round(fs / det.tap_rate_hz))
    noise = float(np.median([r["noise_rms_v"] for r in rows]))
    null = np.ptp(rng.normal(0.0, noise, (2000, n_win)), axis=1)
    vpp = np.array([r["peak_to_peak_v"] for r in rows], float)
    out["null_vpp_v"] = float(np.median(null))
    out["null_vpp_p95_v"] = float(np.percentile(null, 95))
    out["vpp_to_noise_floor_ratio"] = float(np.median(vpp) / np.median(null)) if np.median(null) > 0 else None
    out["fraction_taps_below_null_p95"] = float(np.mean(vpp < np.percentile(null, 95)))
    out["noise_dominated"] = bool(out["vpp_to_noise_floor_ratio"] is not None and out["vpp_to_noise_floor_ratio"] < 2.0)
    if det.params.get("mode_used") == "periodic":
        k = float(det.params.get("accept_k_used", det.params.get("accept_k", 3.0)))
        p_null = 1 - (1 - norm.sf(k)) ** n_win
        out["periodic_null_accept_probability"] = float(p_null)
    # sub-sample position of the main peak (parabolic vertex offset, -0.5..0.5 samples)
    sign = 1.0 if det.polarity == "positive" else -1.0
    phase = np.zeros(len(rows))
    for j, r in enumerate(rows):
        i = int(round(r["t_peak_s"] * fs))
        if 0 < i < len(y) - 1:
            a, b, c = sign * y[i - 1], sign * y[i], sign * y[i + 1]
            den = a - 2 * b + c
            if den < 0:
                phase[j] = float(np.clip(0.5 * (a - c) / den, -0.5, 0.5))
    r_v = _detrend_taps(vpp)
    bins = np.clip(((phase + 0.5) * 10).astype(int), 0, 9)
    means = np.array([r_v[bins == k].mean() if np.any(bins == k) else 0.0 for k in range(10)])
    fitted = means[bins]
    r2 = 1 - float(np.var(r_v - fitted)) / float(np.var(r_v)) if np.var(r_v) > 0 else 0.0
    corrected = vpp - fitted
    mean = float(vpp.mean())
    acf = []
    for lag in range(1, 7):
        acf.append(float(np.corrcoef(r_v[:-lag], r_v[lag:])[0, 1]) if len(r_v) > lag + 2 else None)
    out.update({
        "sampling_phase_r2": float(r2),
        "tap_to_tap_cv_pct": float(np.std(np.diff(vpp)) / np.sqrt(2) / mean * 100) if mean else None,
        "tap_to_tap_cv_phase_corrected_pct": float(np.std(np.diff(corrected)) / np.sqrt(2) / mean * 100) if mean else None,
        "detrended_vpp_acf_lags_1_6": acf,
    })
    warn = []
    step = adc_step(raw) if raw is not None else None
    if step:
        out["adc_step_v"] = step
        out["median_vpp_in_adc_steps"] = float(np.median(vpp) / step)
        out["noise_rms_in_adc_steps"] = float(noise / step)
        if noise < 1.5 * step or np.median(vpp) < 20 * step:
            warn.append(f"The recorder's vertical resolution is coarse for this signal: one ADC step is {step * 1e3:.0f} mV, the "
                        f"median peak-to-peak spans only {np.median(vpp) / step:.0f} steps and the noise RMS {noise / step:.2f} steps. "
                        "Noise below about one step is mostly quantisation, so the noise value reflects the oscilloscope's "
                        "volts-per-division setting as much as the sensor. Use a finer vertical scale.")
    if out["noise_dominated"]:
        warn.append(f"Median peak-to-peak ({np.median(vpp) * 1e3:.0f} mV) is less than twice the peak-to-peak of noise alone "
                    f"({out['null_vpp_v'] * 1e3:.0f} mV); amplitude, drift and repeatability values for this recording mostly reflect noise.")
    elif out["vpp_to_noise_floor_ratio"] is not None and out["vpp_to_noise_floor_ratio"] < 4.0:
        warn.append(f"Median peak-to-peak is only {out['vpp_to_noise_floor_ratio']:.1f} times the noise-only value, so relative "
                    "changes such as drift are attenuated: in synthetic tests with a true -10% drift, ratios of 2.0 to 2.3 gave "
                    "-6.9% to -8.1% and ratios of 4.4 to 5.2 gave -8.3% to -9.2%. Treat drift magnitudes as lower bounds.")
    if r2 > 0.2:
        warn.append(f"{r2:.0%} of the tap-to-tap amplitude variation follows the sub-sample position of the peak (sampling phase), "
                    "so raw tap-to-tap CV overstates the sensor's variability. Sample at 1 ms or faster.")
    if warn:
        out["warnings"] = warn
    return out


def detection_summary(rows: list[dict], det: TapDetection, duration_s: float, fs: float) -> dict:
    n = len(rows)
    out: dict = {"n_taps": n, "polarity": det.polarity, "detection_mode": det.params.get("mode_used"),
                 "rejected_cycles": det.params.get("rejected_cycles", 0), "tap_rate_hz_estimated": det.tap_rate_hz,
                 "duration_s": duration_s, "sampling_frequency_hz": fs}
    if det.tap_rate_hz:
        expected = duration_s * det.tap_rate_hz
        out["expected_taps"] = round(expected)
        out["detection_ratio"] = n / expected if expected else None
    if n > 2:
        t = np.array([r["t_peak_s"] for r in rows])
        iv = np.diff(t)
        out["median_interval_ms"] = float(np.median(iv) * 1e3)
        out["interval_cv"] = float(np.std(iv) / np.mean(iv))
        out["long_gaps"] = int(np.sum(iv > 1.8 * np.median(iv)))
        vpp = np.array([r["peak_to_peak_v"] for r in rows])
        out["median_vpp_v"] = float(np.median(vpp))
        out["mean_vpp_v"] = float(np.mean(vpp))
        snr = np.array([r["snr_db"] for r in rows if r["snr_db"] is not None])
        if len(snr):
            out["median_tap_snr_db"] = float(np.median(snr))
            out["fraction_taps_snr_above_10db"] = float(np.mean(snr > 10))
        widths = [r["pulse_width_ms"] for r in rows if r["pulse_width_ms"] is not None]
        if widths:
            samples_per_width = np.median(widths) / (1000 / fs)
            out["median_pulse_width_ms"] = float(np.median(widths))
            out["samples_per_pulse_width"] = float(samples_per_width)
            if samples_per_width < 3:
                out["resolution_warning"] = (f"Pulses span only about {samples_per_width:.1f} samples at half height; rise time and "
                                             "pulse width are limited by the sampling interval. Sample at 1 ms or faster.")
    return out
