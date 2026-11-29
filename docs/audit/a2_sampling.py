"""A2: sampling-interval and notch effects on amplitude; low-SNR detection validity; noise share of tap-to-tap CV."""
from common import *
from app.ml.synthetic import generate, evaluate_detection
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE

def measure(v, fs, steps=DEFAULT_TAP_PIPELINE, rate=None):
    y, _ = apply_pipeline(v, fs, steps)
    det = detect_taps(y, fs, {"tap_rate_hz": rate})
    rows = extract_features(y, fs, det)
    return det, rows

print("R2/R3: high-SNR pulses (A=0.5 V, noise 0.01 V, no interference), true Vpp = 725 mV")
for w in (2.0, 3.0, 5.0):
    for dt in (0.002, 0.004):
        p = dict(n_taps=1200, sampling_interval_s=dt, pulse_amplitude_v=0.5, noise_std_v=0.01, interference_amp_v=0.0,
                 anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, pulse_width_ms=w, seed=5)
        g = generate(p); fs = 1 / dt
        _, r1 = measure(g["v"], fs)
        _, r2 = measure(g["v"], fs, steps=[DEFAULT_TAP_PIPELINE[1]])
        v1 = np.median([r["peak_to_peak_v"] for r in r1]); v2 = np.median([r["peak_to_peak_v"] for r in r2])
        cv1 = np.std([r["peak_to_peak_v"] for r in r1]) / np.mean([r["peak_to_peak_v"] for r in r1]) * 100
        print(f"  FWHM {w} ms dt={dt*1e3:.0f} ms: Vpp with notch {v1*1e3:.0f} mV ({(v1/0.725-1)*100:+.0f}%), "
              f"without notch {v2*1e3:.0f} mV ({(v2/0.725-1)*100:+.0f}%); CV with zero true gain variation = {cv1:.1f}%")

print("\nR2b: 0 wt% recording re-measured after keeping every second sample (2 ms -> 4 ms)")
db, real = load_real()
d = real[0]; sig = d["sig"]
for label, v, fs in (("2 ms (as recorded)", sig.v, sig.fs), ("4 ms (decimated, no filter)", sig.v[::2], sig.fs / 2)):
    det, rows = measure(v, fs)
    print(f"  {label}: taps {len(rows)}, mode {det.params['mode_used']}, median Vpp {np.median([r['peak_to_peak_v'] for r in rows])*1e3:.0f} mV")

print("\nR12: share of tap-to-tap variance explained by measurement noise (simulated null Vpp spread)")
rng = np.random.default_rng(0)
for c, d in sorted(real.items()):
    rows = d["rows"]; fs = d["sig"].fs; rate = d["fs_row"].summary["tap_rate_hz_estimated"]
    vpp = np.array([r["peak_to_peak_v"] for r in rows]); noise = np.median([r["noise_rms_v"] for r in rows])
    t2t_var = np.var(np.diff(vpp)) / 2
    # noise contribution: Vpp = (signal max + noise) - (signal min + noise) => var approx 2*sigma^2 at two extreme samples
    noise_var = 2 * noise ** 2
    print(f"  {c:2d} wt%: tap-to-tap SD {np.sqrt(t2t_var)*1e3:.0f} mV, expected from noise alone >= {np.sqrt(noise_var)*1e3:.0f} mV "
          f"({noise_var/t2t_var*100:.0f}% of variance)")

print("\nR14: detection validity at realistic SNR (noise 0.03 V, 50 Hz 0.03 V, FWHM 4 ms, 2 ms sampling)")
for amp in (0.05, 0.1, 0.15, 0.3):
    p = dict(n_taps=1500, sampling_interval_s=0.002, pulse_amplitude_v=amp, noise_std_v=0.03, interference_amp_v=0.03,
             anomaly_probability=0.0, drift_pct=0.0, pulse_width_ms=4.0, seed=8)
    g = generate(p)
    det, rows = measure(g["v"], 500.0)
    ev = evaluate_detection(g["truth"]["tap_times_s"], [r["t_peak_s"] for r in rows], 0.02)
    print(f"  A={amp:.2f} V: precision {ev['precision']:.3f} recall {ev['recall']:.3f} F1 {ev['f1']:.3f} (mode {det.params['mode_used']})")
