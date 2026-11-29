"""A4: anomaly flags vs slow drift/time; anomaly fraction tautology; BIC with effective sample size."""
from common import *
from app.anomaly.detector import run_anomaly_detection
from app.drift.analysis import fit_drift_models
from scipy import stats

db, real = load_real()
for c, d in sorted(real.items()):
    rows = d["rows"]
    t = np.array([r["t_peak_s"] for r in rows]); T = t.max()
    out = {}
    for m, kw in (("IF 1%", {"method": "isolation_forest", "contamination": 0.01}), ("IF 5%", {"method": "isolation_forest", "contamination": 0.05}),
                  ("robust z>6", {"method": "robust_z"})):
        res = run_anomaly_detection(rows, kw); f = np.array(res["flags"])
        out[m] = f
    f = out["IF 1%"]
    dec = np.histogram(t[f], bins=10, range=(0, T))[0]
    rho = stats.spearmanr(t, np.array(run_anomaly_detection(rows)["scores"])).correlation
    print(f"{c:2d} wt%: flagged fraction IF1%={out['IF 1%'].mean()*100:.1f}% IF5%={out['IF 5%'].mean()*100:.1f}% robust_z={out['robust z>6'].mean()*100:.2f}%"
          f" | IF1% flags per tenth of recording {dec.tolist()} | Spearman(score, time)={rho:+.2f}")

print("\nBIC model choice with n versus effective n (lag-1 autocorrelation of residuals)")
for c, d in sorted(real.items()):
    rows = d["rows"]; fsr = d["fs_row"]
    t = np.array([r["t_peak_s"] for r in rows]); v = np.array([r["peak_to_peak_v"] for r in rows])
    joins = fsr.summary.get("joins_s") or []
    if joins: m = t < joins[0]; t, v = t[m], v[m]
    fit = fit_drift_models(t, v, n_boot=0)
    n = len(v); neff = fit["effective_sample_size"]
    bic_eff = {k: (neff / n) * n * np.log(m_["rss"] / n) + m_["k"] * np.log(neff) for k, m_ in fit["models"].items()}
    chosen = "constant"
    for nm in ("linear", "exponential"):
        if bic_eff[chosen] - bic_eff[nm] > 10: chosen = nm
    print(f"  {c:2d} wt%: n={n} n_eff={neff:.0f}; selected with n: {fit['selected_model']}; with n_eff: {chosen}; "
          f"dBIC(lin-const) n={fit['models']['constant']['bic']-fit['models']['linear']['bic']:.1f} n_eff={bic_eff['constant']-bic_eff['linear']:.1f}; "
          f"dBIC(exp-lin) n={fit['models']['linear']['bic']-fit['models']['exponential']['bic']:.1f} n_eff={bic_eff['linear']-bic_eff['exponential']:.1f}")
