"""A3: notch quality factor versus pulse distortion and residual mains."""
from common import *
from app.ml.synthetic import generate
from scipy import signal as ss

for dt in (0.002, 0.004):
    fs = 1 / dt
    p = dict(n_taps=1200, sampling_interval_s=dt, pulse_amplitude_v=0.5, noise_std_v=0.01, interference_amp_v=0.0,
             anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, pulse_width_ms=3.0, seed=5)
    clean = generate(p)
    pi = dict(p, interference_amp_v=0.05)
    noisy = generate(pi)
    mains = noisy["v"] - clean["v"]   # same seed: identical pulses and noise, interference isolated
    for q in (15, 30, 60, 100):
        steps = [{"type": "notch", "freq_hz": 50, "q": q, "harmonics": 4}, {"type": "baseline", "method": "rolling_median", "window_s": 1.0}]
        y, _ = apply_pipeline(clean["v"], fs, steps)
        det = detect_taps(y, fs, {"tap_rate_hz": 8.0}); rows = extract_features(y, fs, det)
        vpp = np.median([r["peak_to_peak_v"] for r in rows])
        ym, _ = apply_pipeline(mains, fs, steps[:1])
        resid = np.std(ym[int(2 * fs):-int(2 * fs)]) / np.std(mains)
        print(f"dt={dt*1e3:.0f} ms Q={q:3d}: pulse Vpp bias {(vpp/0.725-1)*100:+.1f}%  mains residual {resid*100:.2f}% of input RMS")
