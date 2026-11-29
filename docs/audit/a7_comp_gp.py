"""A7: compensation leakage and tautology; held-out drift significance; GP identifiability and LOO."""
from common import *
from app.drift.compensation import compensate, _kalman_fit, _slope_pct_per_100s
from app.drift.analysis import binned, _block_indices
from app.ml.synthetic import generate
from app.optimization.gp import run_optimization
from scipy import stats

db, real = load_real()
print("Held-out (second half) drift slope with block-bootstrap CI, and Kalman parameters fitted on all data vs calibration only")
for c, d in sorted(real.items()):
    rows = d["rows"]; joins = d["fs_row"].summary.get("joins_s") or []
    t = np.array([r["t_peak_s"] for r in rows]); v = np.array([r["peak_to_peak_v"] for r in rows])
    if joins: m = t < joins[0]; t, v = t[m], v[m]
    t = t - t.min(); h = t > t.max() / 2
    tb, vb = binned(t[h], v[h], (t[h].max() - t[h].min()) / 100)
    rng = np.random.default_rng(0); sl = []
    for _ in range(500):
        idx = np.sort(_block_indices(len(tb), 10, rng))
        sl.append(stats.theilslopes(vb[idx], tb[idx]).slope * 1e4 / np.median(vb))
    s0 = _slope_pct_per_100s(t[h], v[h])
    y = np.log(v); full = _kalman_fit(y); cal = _kalman_fit(y[~h])
    print(f"  {c:2d} wt%: held-out slope {s0:+.2f} %/100 s, 95% CI [{np.percentile(sl,2.5):+.2f}, {np.percentile(sl,97.5):+.2f}]; "
          f"Kalman q all-data {full['q']:.2e} vs calibration-only {cal['q']:.2e}")

print("\nTautology test on SYNTHETIC data: sensor gain constant, but the applied force steps down 10% at 60% of the run")
p = dict(n_taps=4000, sampling_interval_s=0.004, pulse_amplitude_v=0.6, noise_std_v=0.02, interference_amp_v=0.0,
         anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=5.0, seed=21)
g = generate(p); fs = 250.0
v = g["v"].copy(); tt = np.array(g["truth"]["tap_times_s"])
# emulate a genuine force change: scale pulses after 60% of the duration by 0.9 (signal domain, noise unchanged)
clean = generate(dict(p, noise_std_v=0.0)); noise = g["v"] - clean["v"]
tg = np.arange(len(v)) / fs; step = np.where(tg > 0.6 * tg.max(), 0.9, 1.0)
v2 = clean["v"] * step + noise
y, _ = apply_pipeline(v2, fs, [{"type": "baseline", "method": "rolling_median", "window_s": 1.0}])
det = detect_taps(y, fs, {"tap_rate_hz": 8.0}); rows = extract_features(y, fs, det)
t = np.array([r["t_peak_s"] for r in rows]); a = np.array([r["peak_to_peak_v"] for r in rows])
for m in ("moving_reference", "kalman", "robust_normalization"):
    r = compensate(t, a, method=m)
    print(f"  {m:21s}: verdict improves_stability={r['metrics']['improves_stability']}, held-out reduction {r['metrics']['drift_trend_reduction_pct_held_out']}"
          f" | true post-step level 0.90; compensated post/pre ratio {np.median(np.array(r['series']['compensated'])[np.array(r['series']['t'])>0.7*t.max()])/np.median(np.array(r['series']['compensated'])[np.array(r['series']['t'])<0.5*t.max()]):.3f}")

print("\nGP on the four measured points (median Vpp), hyperparameters and leave-one-out prediction")
obs = []
for c, d in sorted(real.items()):
    obs.append({"composition_wt_pct": c, "value": float(np.median([r["peak_to_peak_v"] for r in d["rows"]])), "n_recordings": 1, "experiment_ids": []})
res = run_optimization(obs)
print("  kernel:", res["kernel"])
errs, errs_mean = [], []
for i in range(len(obs)):
    tr = [o for j, o in enumerate(obs) if j != i]
    r = run_optimization(tr)
    mu = np.interp(obs[i]["composition_wt_pct"], r["grid"], r["mean"]); sd = np.interp(obs[i]["composition_wt_pct"], r["grid"], r["std"])
    errs.append(mu - obs[i]["value"]); errs_mean.append(np.mean([o["value"] for o in tr]) - obs[i]["value"])
    print(f"  leave out {obs[i]['composition_wt_pct']:2d} wt%: true {obs[i]['value']:.3f} predicted {mu:.3f} +/- {1.96*sd:.3f}  (mean-of-others {np.mean([o['value'] for o in tr]):.3f})")
print(f"  LOO RMSE GP {np.sqrt(np.mean(np.square(errs))):.3f} V vs predicting the mean of the others {np.sqrt(np.mean(np.square(errs_mean))):.3f} V")
