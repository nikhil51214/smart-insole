"""A1: is per-tap peak-to-peak biased by noise? Null test and amplitude-recovery test."""
from common import *
from app.ml.synthetic import generate
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE

db, real = load_real()
print("Real recordings: window samples, median noise, null range (simulated), median Vpp")
rng = np.random.default_rng(0)
for c, d in sorted(real.items()):
    rows = d["rows"]; fs = d["sig"].fs
    rate = d["fs_row"].summary["tap_rate_hz_estimated"]
    nwin = int(fs / rate)  # cycle window = one period
    noise = np.median([r["noise_rms_v"] for r in rows])
    null = np.median([np.ptp(rng.normal(0, noise, nwin)) for _ in range(4000)])
    vpp = np.median([r["peak_to_peak_v"] for r in rows])
    print(f"  {c:2d} wt%: fs={fs:.0f} Hz window={nwin} samples noise={noise*1e3:.1f} mV  null Vpp={null*1e3:.0f} mV  "
          f"measured Vpp={vpp*1e3:.0f} mV  null/measured={null/vpp:.2f}  ratio={d['fs_row'].summary.get('detection_ratio'):.3f} mode={d['fs_row'].summary.get('detection_mode')}")

def run(params):
    g = generate(params)
    t, v = g["t"], g["v"]
    fs = 1 / params["sampling_interval_s"]
    y, _ = apply_pipeline(v, fs, DEFAULT_TAP_PIPELINE)
    det = detect_taps(y, fs, {"tap_rate_hz": None})
    rows = extract_features(y, fs, det)
    s = detection_summary(rows, det, len(v) / fs, fs)
    return g, rows, s, det

print("\nNull test: pure noise matched to 0 wt% (2 ms, 31.6 mV) with NO pulses, 8 Hz rate supplied")
for amp in (0.0,):
    p = dict(n_taps=2000, sampling_interval_s=0.002, pulse_amplitude_v=amp, noise_std_v=0.0316, interference_amp_v=0.0,
             anomaly_probability=0.0, drift_pct=0.0, seed=1)
    g = generate(p); fs = 500.0
    y, _ = apply_pipeline(g["v"], fs, DEFAULT_TAP_PIPELINE)
    det = detect_taps(y, fs, {"tap_rate_hz": 8.0})
    rows = extract_features(y, fs, det)
    print(f"  detected 'taps'={len(rows)} of 2000 cycles, mode={det.params['mode_used']}, median Vpp={np.median([r['peak_to_peak_v'] for r in rows])*1e3:.0f} mV"
          if rows else "  none detected")

print("\nAmplitude recovery: true press amplitude vs measured median Vpp (release ratio 0.45 -> true Vpp = 1.45*A)")
for fs_ms in (2, 4):
    for amp in (0.02, 0.05, 0.1, 0.2, 0.5):
        p = dict(n_taps=1500, sampling_interval_s=fs_ms / 1000, pulse_amplitude_v=amp, noise_std_v=0.03, interference_amp_v=0.03,
                 anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, pulse_width_ms=4.0, seed=3)
        g, rows, s, det = run(p)
        true_vpp = 1.45 * amp
        med = np.median([r["peak_to_peak_v"] for r in rows]) if rows else float("nan")
        print(f"  dt={fs_ms} ms A={amp:5.2f} V  true Vpp={true_vpp*1e3:6.0f} mV  measured={med*1e3:6.0f} mV  bias={(med/true_vpp-1)*100:+6.0f}%  "
              f"detected={len(rows)} mode={det.params['mode_used']}")
