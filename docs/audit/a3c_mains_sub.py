"""Compare notch Q=15 against block least-squares mains subtraction with tracked frequency."""
from common import *
from app.ml.synthetic import generate
from scipy import signal as ss

def track_freq(v, fs, f0=50.0, block_s=20.0):
    seg = int(block_s * fs); cs, fr = [], []
    for a in range(0, max(1, len(v) - seg + 1), seg // 2):
        x = v[a:a + seg]
        if len(x) < seg: break
        f, P = ss.welch(x - x.mean(), fs=fs, nperseg=len(x), window="hann")
        m = (f > f0 - 1) & (f < f0 + 1)
        k = np.argmax(P[m]); i = np.where(m)[0][k]
        if 0 < i < len(P) - 1:  # parabolic refinement on log power
            y0, y1, y2 = np.log(P[i-1:i+2] + 1e-30); d = 0.5 * (y0 - y2) / (y0 - 2*y1 + y2)
        else: d = 0
        cs.append(a + seg / 2); fr.append(f[i] + d * (f[1] - f[0]))
    if not fr: return np.full(len(v), f0)
    return np.interp(np.arange(len(v)), cs, fr)

def ls_subtract(v, fs, f0=50.0, harmonics=4, block_s=1.0):
    finst = track_freq(v, fs, f0)
    phase = 2 * np.pi * np.cumsum(finst) / fs
    y = v.copy(); n = int(block_s * fs); nyq = fs / 2
    hs = [h for h in range(1, harmonics + 1) if h * f0 < 0.98 * nyq]
    for a in range(0, len(v), n):
        sl = slice(a, min(len(v), a + n))
        ph = phase[sl]
        X = np.column_stack([f(h * ph) for h in hs for f in (np.cos, np.sin)])
        xb = v[sl] - np.median(v[sl])
        coef, *_ = np.linalg.lstsq(X, xb, rcond=None)
        y[sl] = v[sl] - X @ coef
    return y

def mains_power(x, fs):
    f, P = ss.welch(x - np.mean(x), fs=fs, nperseg=int(16 * fs))
    return sum(P[(np.abs(f - 50 * h) < 0.6)].sum() for h in (1, 2))

print("Synthetic pulse bias (FWHM 3 ms, A=0.5, interference 0.05 V at 50.2 Hz):")
for dt in (0.002, 0.004):
    fs = 1 / dt
    p = dict(n_taps=1200, sampling_interval_s=dt, pulse_amplitude_v=0.5, noise_std_v=0.01, interference_amp_v=0.05,
             interference_freq_hz=50.2, anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, pulse_width_ms=3.0, seed=5)
    g = generate(p)
    base = [{"type": "baseline", "method": "rolling_median", "window_s": 1.0}]
    for name, y0 in (("notch Q15", apply_pipeline(g["v"], fs, [{"type": "notch", "freq_hz": 50, "q": 15, "harmonics": 4}])[0]),
                     ("LS subtraction", ls_subtract(g["v"], fs))):
        y, _ = apply_pipeline(y0, fs, base)
        det = detect_taps(y, fs, {"tap_rate_hz": 8.0}); rows = extract_features(y, fs, det)
        print(f"  dt={dt*1e3:.0f} ms {name:15s}: Vpp bias {(np.median([r['peak_to_peak_v'] for r in rows])/0.725-1)*100:+.1f}%  "
              f"residual mains {mains_power(y0, fs)/mains_power(g['v'], fs)*100:.2f}%")

print("Real recordings, residual 50+100 Hz band power relative to raw:")
db, real = load_real()
for c, d in sorted(real.items()):
    v, fs = d["sig"].v, d["sig"].fs
    yn, _ = apply_pipeline(v, fs, [{"type": "notch", "freq_hz": 50, "q": 15, "harmonics": 4}])
    yl = ls_subtract(v, fs)
    print(f"  {c:2d} wt%: notch Q15 {mains_power(yn, fs)/mains_power(v, fs)*100:.2f}%   LS subtraction {mains_power(yl, fs)/mains_power(v, fs)*100:.2f}%")
