"""Frequency-domain analysis: FFT amplitude spectrum, Welch PSD, tap-rate estimation and SNR."""
from __future__ import annotations

import numpy as np
from scipy import signal


def amplitude_spectrum(x: np.ndarray, fs: float, max_seconds: float | None = 60.0) -> tuple[np.ndarray, np.ndarray]:
    if max_seconds:
        x = x[: int(max_seconds * fs)]
    x = x - np.mean(x)
    w = np.hanning(len(x))
    F = np.abs(np.fft.rfft(x * w)) * 2 / np.sum(w)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return f, F


def welch_psd(x: np.ndarray, fs: float, seg_seconds: float = 8.0) -> tuple[np.ndarray, np.ndarray]:
    nper = int(min(len(x), max(256, seg_seconds * fs)))
    f, p = signal.welch(x - np.mean(x), fs=fs, nperseg=nper, detrend="constant")
    return f, p


def estimate_tap_rate(x: np.ndarray, fs: float, fmin: float = 0.3, fmax: float = 25.0, mains: float = 50.0) -> float | None:
    """Fundamental tap frequency.

    1. Signed autocorrelation of the median-removed signal (a rectified envelope would count the
       positive and negative lobe of each tap separately and double the rate).
    2. Parabolic interpolation of the autocorrelation peak for sub-sample period resolution.
    3. Harmonic-comb refinement on a long-window PSD.
    """
    seg = x[: int(min(len(x), 120 * fs))]
    sx = seg - np.median(seg)
    n = len(sx)
    if n < fs * 4:
        return None
    ac = np.fft.irfft(np.abs(np.fft.rfft(sx, 2 * n)) ** 2)[:n]
    ac /= ac[0] or 1
    lo, hi = max(2, int(fs / fmax)), int(min(n - 2, fs / fmin))
    if hi <= lo + 2:
        return None
    peaks, _ = signal.find_peaks(ac[lo:hi])
    if not len(peaks):
        return None
    best = peaks[np.argmax(ac[lo:hi][peaks])]
    strong = peaks[ac[lo:hi][peaks] >= 0.7 * ac[lo + best]]
    lag = lo + int(strong[0])
    if ac[lag] < 0.05:
        return None
    y0, y1, y2 = ac[lag - 1], ac[lag], ac[lag + 1]
    denom = y0 - 2 * y1 + y2
    frac = 0.5 * (y0 - y2) / denom if denom != 0 else 0.0
    f0 = fs / (lag + frac)
    if abs(f0 - mains) < 1:
        return None
    return refine_harmonic_comb(seg, fs, f0)


def refine_harmonic_comb(x: np.ndarray, fs: float, f0: float, rel_span: float = 0.03, n_grid: int = 301) -> float:
    f, p = welch_psd(x, fs, seg_seconds=32)
    nyq = fs / 2
    best_f, best_score = f0, -np.inf
    for cand in np.linspace(f0 * (1 - rel_span), f0 * (1 + rel_span), n_grid):
        ks = np.arange(1, int(nyq // cand) + 1)[:20]
        score = float(np.sum(np.interp(ks * cand, f, p)))
        if score > best_score:
            best_f, best_score = cand, score
    return float(best_f)


def band_amplitude(f: np.ndarray, F: np.ndarray, center: float, half_width: float) -> float:
    m = np.abs(f - center) <= half_width
    return float(F[m].max()) if np.any(m) else 0.0


def harmonic_mask(f: np.ndarray, f0: float | None, nyq: float, df: float, max_harmonics: int = 60) -> np.ndarray:
    m = np.zeros_like(f, bool)
    if not f0:
        return m
    for k in range(1, max_harmonics + 1):
        fk = f0 * k
        if fk >= nyq:
            break
        m |= np.abs(f - fk) <= max(2 * df, 0.004 * fk + 0.1)
    return m


def snr_metrics(raw: np.ndarray, processed: np.ndarray, fs: float, tap_hz: float | None, mains_hz: float = 50.0) -> dict:
    """Spectral signal-to-noise and signal-to-interference estimates (Welch PSD, 16 s segments).

    signal       = power in narrow bands at every harmonic of the tap rate up to Nyquist
                   (sharp pulses spread their energy over many harmonics)
    interference = power in bands at the mains frequency and its harmonics (excluding tap bands)
    noise        = all remaining power between 0.5 Hz and Nyquist
    """
    out: dict = {"tap_frequency_hz": tap_hz, "mains_frequency_hz": mains_hz}
    for label, x in (("raw", raw), ("processed", processed)):
        f, p = welch_psd(x, fs, seg_seconds=16)
        df = f[1] - f[0]
        nyq = fs / 2
        tap_mask = harmonic_mask(f, tap_hz, nyq, df)
        mains_mask = np.zeros_like(f, bool)
        for h in range(1, 10):
            if mains_hz * h < nyq:
                mains_mask |= np.abs(f - mains_hz * h) <= max(0.5, 2 * df)
        valid = f >= 0.5
        sig_bins = tap_mask & valid & ~mains_mask
        noise_bins = valid & ~tap_mask & ~mains_mask
        # noise also falls inside the tap-harmonic bands; estimate that floor from neighbouring noise bins and move it
        # from the signal to the noise total (otherwise SNR is biased upwards, most for weak signals)
        floor = np.interp(f, f[noise_bins], p[noise_bins]) if noise_bins.sum() > 2 else np.zeros_like(p)
        sig_p = float(np.clip(p[sig_bins] - floor[sig_bins], 0, None).sum() * df)
        int_p = float(p[mains_mask & valid].sum() * df)
        noise_p = float((p[noise_bins].sum() + np.minimum(p[sig_bins], floor[sig_bins]).sum()) * df)
        out[label] = {"signal_power_v2": sig_p, "interference_power_v2": int_p, "noise_power_v2": noise_p,
                      "snr_db": float(10 * np.log10(sig_p / noise_p)) if sig_p > 0 and noise_p > 0 else None,
                      "sir_db": float(10 * np.log10(sig_p / int_p)) if sig_p > 0 and int_p > 0 else None}
    out["definition"] = ("Welch PSD (16 s segments). Signal = power at every harmonic of the tap rate up to Nyquist, minus the noise floor "
                         "interpolated from neighbouring bins; "
                         "interference = power at mains frequency and harmonics; noise = remaining power from 0.5 Hz to Nyquist. "
                         "SNR = signal/noise, SIR = signal/interference, both in dB.")
    return out
