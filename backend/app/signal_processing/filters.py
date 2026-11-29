"""Configurable, non-destructive filter pipeline. Every step returns a new array."""
from __future__ import annotations

import numpy as np
from scipy import ndimage, signal

FILTER_TYPES = {
    "baseline": "Baseline correction (subtract rolling median or linear trend)",
    "normalize": "Normalization (z-score, robust z-score or min-max)",
    "moving_average": "Moving-average smoothing",
    "median": "Median filter (removes isolated spikes)",
    "lowpass": "Butterworth low-pass (zero-phase)",
    "highpass": "Butterworth high-pass (zero-phase)",
    "notch": "IIR notch at mains frequency and harmonics",
    "mains_subtract": "Tracked least-squares subtraction of mains frequency and harmonics",
}


class FilterError(ValueError):
    pass


def _odd(n: int) -> int:
    n = max(1, int(n))
    return n if n % 2 else n + 1


def track_mains_frequency(x: np.ndarray, fs: float, f0: float = 50.0, block_s: float = 20.0) -> np.ndarray:
    """Instantaneous mains frequency per sample, from the spectral peak within f0 +/- 1 Hz of overlapping blocks.

    Grid frequencies wander by a few tenths of a hertz over minutes (49.9 to 50.3 Hz in the supplied recordings),
    so a fixed-frequency model leaves residual interference.
    """
    from scipy import signal as ss
    n = int(block_s * fs)
    if len(x) < n:
        n = len(x)
    centres, freqs = [], []
    for a in range(0, len(x) - n + 1, max(1, n // 2)):
        seg = x[a : a + n]
        f, p = ss.welch(seg - seg.mean(), fs=fs, nperseg=len(seg), window="hann")
        m = np.where((f > f0 - 1) & (f < f0 + 1))[0]
        if not len(m):
            continue
        i = int(m[np.argmax(p[m])])
        d = 0.0
        if 0 < i < len(p) - 1:
            y0, y1, y2 = np.log(p[i - 1 : i + 2] + 1e-300)
            den = y0 - 2 * y1 + y2
            d = 0.5 * (y0 - y2) / den if den < 0 else 0.0
        centres.append(a + n / 2)
        freqs.append(f[i] + float(np.clip(d, -0.5, 0.5)) * (f[1] - f[0]))
    if not freqs:
        return np.full(len(x), f0)
    return np.interp(np.arange(len(x)), centres, freqs)


def mains_subtract(x: np.ndarray, fs: float, f0: float = 50.0, harmonics: int = 4, block_s: float = 1.0) -> tuple[np.ndarray, list[float]]:
    """Remove mains interference by least-squares fitting of sinusoids at the tracked frequency and harmonics.

    Each block (default 1 s) gets its own amplitudes and phases, so slow amplitude changes are followed. Unlike a
    notch filter, this leaves the broadband tap pulses almost untouched: in synthetic tests a 50 Hz notch with Q = 15
    reduced the peak-to-peak voltage of 3 ms pulses by 13% at 2 ms sampling and 5% at 4 ms, a sampling-dependent
    bias, whereas subtraction changed it by less than 4% at both rates.
    """
    nyq = fs / 2
    hs = [h for h in range(1, harmonics + 1) if h * f0 < 0.98 * nyq]
    if not hs:
        raise FilterError(f"Mains frequency {f0:g} Hz is above the Nyquist frequency ({nyq:g} Hz) for this sampling rate.")
    finst = track_mains_frequency(x, fs, f0)
    phase = 2 * np.pi * np.cumsum(finst) / fs
    y = x.copy()
    n = max(int(block_s * fs), 4 * len(hs) + 4)
    for a in range(0, len(x), n):
        sl = slice(a, min(len(x), a + n))
        if sl.stop - sl.start < 4 * len(hs) + 2:
            sl = slice(max(0, sl.stop - n), sl.stop)
        ph = phase[sl]
        X = np.column_stack([fn(h * ph) for h in hs for fn in (np.cos, np.sin)])
        xb = x[sl] - np.median(x[sl])
        coef, *_ = np.linalg.lstsq(X, xb, rcond=None)
        y[sl] = x[sl] - X @ coef
    return y, [h * f0 for h in hs]


def apply_step(x: np.ndarray, fs: float, step: dict) -> tuple[np.ndarray, str]:
    kind = step.get("type")
    nyq = fs / 2.0
    if kind == "baseline":
        method = step.get("method", "rolling_median")
        if method == "linear":
            return signal.detrend(x, type="linear"), "linear detrend"
        win_s = float(step.get("window_s", 1.0))
        n = _odd(win_s * fs)
        # rolling median on a decimated copy for speed, then interpolated back
        stride = max(1, n // 50)
        base = ndimage.median_filter(x[::stride], size=_odd(n / stride), mode="nearest")
        base = np.interp(np.arange(len(x)), np.arange(0, len(x), stride)[: len(base)], base)
        return x - base, f"baseline removed (rolling median {win_s:g} s)"
    if kind == "normalize":
        method = step.get("method", "robust_z")
        if method == "zscore":
            return (x - x.mean()) / (x.std() or 1.0), "z-score normalized"
        if method == "minmax":
            rng = x.max() - x.min() or 1.0
            return (x - x.min()) / rng, "min-max normalized"
        med = np.median(x)
        mad = np.median(np.abs(x - med)) * 1.4826 or 1.0
        return (x - med) / mad, "robust z-score normalized"
    if kind == "moving_average":
        n = _odd(float(step.get("window_ms", 10)) / 1000 * fs)
        return ndimage.uniform_filter1d(x, size=n, mode="nearest"), f"moving average ({n} samples)"
    if kind == "median":
        n = _odd(float(step.get("window_ms", 12)) / 1000 * fs)
        if n < 3:
            n = 3
        return signal.medfilt(x, kernel_size=n), f"median filter ({n} samples)"
    if kind in ("lowpass", "highpass"):
        fc = float(step.get("cutoff_hz", 40 if kind == "lowpass" else 0.5))
        order = int(step.get("order", 4))
        if not 0 < fc < nyq:
            raise FilterError(f"{kind} cutoff {fc} Hz must lie between 0 and the Nyquist frequency {nyq:g} Hz.")
        sos = signal.butter(order, fc, btype="low" if kind == "lowpass" else "high", fs=fs, output="sos")
        return signal.sosfiltfilt(sos, x), f"Butterworth {kind} {fc:g} Hz, order {order}"
    if kind == "notch":
        f0 = float(step.get("freq_hz", 50))
        q = float(step.get("q", 15))
        harmonics = int(step.get("harmonics", 4))
        y = x.copy()
        applied = []
        for h in range(1, harmonics + 1):
            f = f0 * h
            if f >= nyq * 0.98:
                break
            b, a = signal.iirnotch(f, q, fs)
            y = signal.filtfilt(b, a, y)
            applied.append(f"{f:g}")
        if not applied:
            raise FilterError(f"Notch at {f0:g} Hz is above the Nyquist frequency ({nyq:g} Hz) for this sampling rate.")
        return y, f"notch at {', '.join(applied)} Hz (Q={q:g})"
    if kind == "mains_subtract":
        f0 = float(step.get("freq_hz", 50))
        y, hs = mains_subtract(x, fs, f0, int(step.get("harmonics", 4)), float(step.get("block_s", 1.0)))
        return y, f"mains subtracted at {', '.join(f'{h:g}' for h in hs)} Hz (tracked frequency, least squares)"
    raise FilterError(f"Unknown filter type '{kind}'.")


def apply_pipeline(x: np.ndarray, fs: float, steps: list[dict]) -> tuple[np.ndarray, list[str]]:
    y = np.asarray(x, float)
    log = []
    for st in steps or []:
        if not st.get("enabled", True):
            continue
        y, desc = apply_step(y, fs, st)
        log.append(desc)
    return y, log


DEFAULT_TAP_PIPELINE = [
    {"type": "mains_subtract", "freq_hz": 50, "harmonics": 4},
    {"type": "baseline", "method": "rolling_median", "window_s": 1.0},
]
