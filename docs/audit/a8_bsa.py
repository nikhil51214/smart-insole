"""A8: selection-free amplitude by block-synchronous averaging (BSA) on a clock fitted to accepted taps."""
from common import *
from app.ml.synthetic import generate
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE
from app.drift.analysis import window_change

def clock_times(peaks_t, t_end, rate):
    """All cycle times on a clock fitted to accepted peaks: cycle index by unwrapping, local linear fit per 20 s."""
    T = 1 / rate
    k = np.round((peaks_t - peaks_t[0]) / T).astype(int)
    # refine T globally with robust fit, then unwrap again
    from scipy import stats
    slope, icpt, *_ = stats.theilslopes(peaks_t, k)
    k = np.round((peaks_t - icpt) / slope).astype(int)
    kk = np.arange(k.min(), int((t_end - icpt) / slope) + 1)
    # local correction: interpolate residual phase (median in windows of 160 cycles)
    resid = peaks_t - (icpt + slope * k)
    grid = np.arange(kk.min(), kk.max() + 160, 160)
    med = [np.median(resid[(k >= g - 80) & (k < g + 80)]) if np.any((k >= g - 80) & (k < g + 80)) else np.nan for g in grid]
    med = np.array(med); ok = np.isfinite(med)
    corr = np.interp(kk, grid[ok], med[ok])
    return icpt + slope * kk + corr

def bsa(y, fs, ct, rate, block_s=10.0, pre=0.3, post=0.7):
    T = int(fs / rate); a0, b0 = int(pre * T), int(post * T)
    out_t, out_v = [], []
    for s in np.arange(ct.min(), ct.max(), block_s):
        sel = ct[(ct >= s) & (ct < s + block_s)]
        idx = [int(round(c * fs)) for c in sel if int(round(c * fs)) - a0 >= 0 and int(round(c * fs)) + b0 <= len(y)]
        if len(idx) < 20: continue
        W = np.mean([y[i - a0:i + b0] for i in idx], axis=0)
        out_t.append(s + block_s / 2); out_v.append(np.ptp(W))
    return np.array(out_t), np.array(out_v)

def per_tap_and_bsa(v, fs, rate_hint=None):
    y, _ = apply_pipeline(v, fs, DEFAULT_TAP_PIPELINE)
    det = detect_taps(y, fs, {"tap_rate_hz": rate_hint}); rows = extract_features(y, fs, det)
    t = np.array([r["t_peak_s"] for r in rows]); a = np.array([r["peak_to_peak_v"] for r in rows])
    wc = window_change(t, a, 50.0)["pct"]
    ct = clock_times(np.array([p / fs for p in det.peaks]), len(y) / fs, det.tap_rate_hz)
    tb, vb = bsa(y, fs, ct, det.tap_rate_hz)
    first, last = np.mean(vb[tb <= tb.min() + 50]), np.mean(vb[tb >= tb.max() - 50])
    return len(rows), np.median(a), wc, (last / first - 1) * 100, np.median(vb)

print("Synthetic validation: true linear drift -10%, FWHM 4 ms, noise 0.03 V, 50 Hz 0.03 V, 2 ms jitter")
for dt in (0.002, 0.004):
    for amp in (0.06, 0.1, 0.2, 0.5):
        res = []
        for seed in (1, 2, 3):
            g = generate(dict(n_taps=3200, sampling_interval_s=dt, pulse_amplitude_v=amp, noise_std_v=0.03, interference_amp_v=0.03,
                              anomaly_probability=0.0, drift_pct=-10.0, drift_type="linear", gain_variation_pct=3.0, pulse_width_ms=4.0, seed=seed))
            res.append(per_tap_and_bsa(g["v"], 1 / dt, 8.0))
        r = np.array(res)
        print(f"  dt={dt*1e3:.0f} ms A={amp:.2f}: taps {r[:,0].mean():.0f}/3200, per-tap drift {r[:,2].mean():+.1f}% (sd {r[:,2].std():.1f}), "
              f"BSA drift {r[:,3].mean():+.1f}% (sd {r[:,3].std():.1f})")

print("Real recordings (first continuous capture):")
db, real = load_real()
for c, d in sorted(real.items()):
    sig = d["sig"]; v = sig.v; fs = sig.fs
    joins = d["fs_row"].summary.get("joins_s") or []
    if joins: v = v[: int(joins[0] * fs)]
    n, med, wc, bd, bmed = per_tap_and_bsa(v, fs)
    print(f"  {c:2d} wt%: taps {n}, per-tap median Vpp {med*1e3:.0f} mV, per-tap drift {wc:+.1f}% | BSA Vpp {bmed*1e3:.0f} mV, BSA drift {bd:+.1f}%")
