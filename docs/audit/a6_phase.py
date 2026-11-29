"""A6: does sub-sample sampling phase drive tap-to-tap amplitude variation? Test 3-point peak interpolation."""
from common import *
from app.ml.synthetic import generate
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE

def interp_peak(y, i, sign=1.0):
    """Return interpolated extreme value and sub-sample offset at sample i (sign=+1 max, -1 min)."""
    if i <= 0 or i >= len(y) - 1: return y[i], 0.0
    a, b, c = sign * y[i-1], sign * y[i], sign * y[i+1]
    if a > 0 and b > 0 and c > 0:
        la, lb, lc = np.log(a), np.log(b), np.log(c)
        den = la - 2*lb + lc
        if den < 0:
            d = 0.5 * (la - lc) / den
            if abs(d) <= 0.5: return sign * np.exp(lb - 0.25 * (la - lc) * d), d
    den = a - 2*b + c
    if den < 0:
        d = 0.5 * (a - c) / den
        if abs(d) <= 0.5: return sign * (b - 0.25 * (a - c) * d), d
    return y[i], 0.0

def vpp_series(y, fs, det, rows):
    T = int(fs / det.tap_rate_hz); out_s, out_i, ph = [], [], []
    for r in rows:
        pk = int(round(r["t_peak_s"] * fs)); a, b = max(0, pk - int(0.3*T)), min(len(y), pk + int(0.7*T))
        seg = y[a:b] - r["local_baseline_v"]
        imax, imin = int(np.argmax(seg)), int(np.argmin(seg))
        pmax, dmax = interp_peak(seg, imax, 1.0); pmin, _ = interp_peak(seg, imin, -1.0)
        out_s.append(seg[imax] - seg[imin]); out_i.append(pmax - pmin); ph.append(dmax)
    return np.array(out_s), np.array(out_i), np.array(ph)

def acf(v, k):
    v = v - np.convolve(v, np.ones(41)/41, mode="same"); v = v[25:-25]
    return np.corrcoef(v[:-k], v[k:])[0, 1]

def r2_phase(v, ph):
    v = v - np.convolve(v, np.ones(41)/41, mode="same"); v, ph = v[25:-25], ph[25:-25]
    bins = np.linspace(-0.5, 0.5, 11); idx = np.clip(np.digitize(ph, bins) - 1, 0, 9)
    fitted = np.array([np.mean(v[idx == k]) if np.any(idx == k) else 0 for k in range(10)])[idx]
    return 1 - np.var(v - fitted) / np.var(v)

print("Synthetic, zero true gain variation, noise 0.005 V, true Vpp 725 mV:")
for w, dt in ((3.0, 0.004), (5.0, 0.004), (3.0, 0.002)):
    p = dict(n_taps=1500, sampling_interval_s=dt, pulse_amplitude_v=0.5, noise_std_v=0.005, interference_amp_v=0.0, tap_rate_hz=8.009,
             anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, timing_jitter_ms=0.3, pulse_width_ms=w, seed=11)
    g = generate(p); fs = 1 / dt
    y, _ = apply_pipeline(g["v"], fs, [DEFAULT_TAP_PIPELINE[1]])
    det = detect_taps(y, fs, {"tap_rate_hz": 8.009}); rows = extract_features(y, fs, det)
    s, i, ph = vpp_series(y, fs, det, rows)
    print(f"  FWHM {w} ms dt {dt*1e3:.0f} ms: sampled Vpp median {np.median(s)*1e3:.0f} mV CV {np.std(s)/np.mean(s)*100:.1f}% R2(phase) {r2_phase(s, ph):.2f} | "
          f"interpolated median {np.median(i)*1e3:.0f} mV CV {np.std(i)/np.mean(i)*100:.1f}%")

print("Real recordings:")
db, real = load_real()
for c, d in sorted(real.items()):
    fsr = d["fs_row"]; fs = d["sig"].fs; y = d["y"]
    class Det: pass
    det = Det(); det.tap_rate_hz = fsr.summary["tap_rate_hz_estimated"]
    s, i, ph = vpp_series(y, fs, det, d["rows"])
    print(f"  {c:2d} wt%: sampled CV {np.std(s)/np.mean(s)*100:.1f}% R2(Vpp~phase) {r2_phase(s, ph):.2f} ACF lag2/3/4 {acf(s,2):+.2f}/{acf(s,3):+.2f}/{acf(s,4):+.2f} | "
          f"interpolated CV {np.std(i)/np.mean(i)*100:.1f}% ACF lag2/3/4 {acf(i,2):+.2f}/{acf(i,3):+.2f}/{acf(i,4):+.2f} median {np.median(s)*1e3:.0f}->{np.median(i)*1e3:.0f} mV")
