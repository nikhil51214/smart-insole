"""A10: does subtracting the simulated noise floor from window medians correct the drift attenuation?"""
from common import *
from app.ml.synthetic import generate
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE
from app.signal_processing.taps import amplitude_diagnostics
for dt in (0.002, 0.004):
    for amp in (0.1, 0.2, 0.5):
        raw, cor = [], []
        for seed in (1, 2, 3):
            g = generate(dict(n_taps=3200, sampling_interval_s=dt, pulse_amplitude_v=amp, noise_std_v=0.03, interference_amp_v=0.03,
                              anomaly_probability=0.0, drift_pct=-10.0, drift_type="linear", gain_variation_pct=3.0, pulse_width_ms=4.0, seed=seed))
            fs = 1 / dt
            y, _ = apply_pipeline(g["v"], fs, DEFAULT_TAP_PIPELINE)
            det = detect_taps(y, fs, {"tap_rate_hz": 8.0}); rows = extract_features(y, fs, det)
            d = amplitude_diagnostics(y, fs, rows, det)
            t = np.array([r["t_peak_s"] for r in rows]); a = np.array([r["peak_to_peak_v"] for r in rows])
            f, l = np.median(a[t <= t.min() + 50]), np.median(a[t >= t.max() - 50])
            raw.append((l / f - 1) * 100); nf = d["null_vpp_v"]
            cor.append(((l - nf) / (f - nf) - 1) * 100)
        print(f"dt={dt*1e3:.0f} ms A={amp}: raw {np.mean(raw):+.1f}%  floor-corrected {np.mean(cor):+.1f}%  (true -10%) ratio={d['vpp_to_noise_floor_ratio']:.2f} mode={det.params['mode_used']}")
