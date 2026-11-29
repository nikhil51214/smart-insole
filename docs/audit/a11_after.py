from common import *
from app.ml.synthetic import generate, evaluate_detection
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE
from app.anomaly.detector import run_anomaly_detection
from scipy import stats
print("Detection at realistic SNR after fixes (noise 0.03 V, 50 Hz 0.03 V, FWHM 4 ms, 2 ms sampling):")
for amp in (0.05, 0.1, 0.15, 0.3):
    g = generate(dict(n_taps=1500, sampling_interval_s=0.002, pulse_amplitude_v=amp, noise_std_v=0.03, interference_amp_v=0.03,
                      anomaly_probability=0.0, drift_pct=0.0, pulse_width_ms=4.0, seed=8))
    y, _ = apply_pipeline(g["v"], 500.0, DEFAULT_TAP_PIPELINE)
    det = detect_taps(y, 500.0, {}); rows = extract_features(y, 500.0, det)
    ev = evaluate_detection(g["truth"]["tap_times_s"], [r["t_peak_s"] for r in rows], 0.02)
    print(f"  A={amp:.2f}: precision {ev['precision']:.3f} recall {ev['recall']:.3f} F1 {ev['f1']:.3f} (mode {det.params['mode_used']})")
db, real = load_real()
print("Anomaly flags on real data after local detrending (IF 1%):")
for c, d in sorted(real.items()):
    rows = d["rows"]; t = np.array([r["t_peak_s"] for r in rows]); res = run_anomaly_detection(rows)
    f = np.array(res["flags"]); dec = np.histogram(t[f], bins=10, range=(0, t.max()))[0]
    print(f"  {c:2d} wt%: flags per tenth {dec.tolist()}  Spearman(score,time) {stats.spearmanr(t, res['scores']).correlation:+.2f}  robust rate {res['report']['robust_z_rate']*100:.2f}%")
