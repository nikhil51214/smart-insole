from common import *
db, real = load_real()
for c, d in sorted(real.items()):
    rows = d["rows"]
    v = np.array([r["peak_to_peak_v"] for r in rows]); v = v - np.convolve(v, np.ones(41)/41, mode="same")
    v = v[25:-25]
    acf = [np.corrcoef(v[:-k], v[k:])[0, 1] for k in range(1, 9)]
    iv = np.diff([r["t_peak_s"] for r in rows])
    print(f"{c:2d} wt%: ACF of detrended Vpp lags 1-8: {np.round(acf, 2)}  interval median {np.median(iv)*1e3:.1f} ms")
