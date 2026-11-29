from common import *
db, real = load_real()
for c, d in sorted(real.items()):
    v = d["sig"].v
    u = np.unique(np.round(v, 9)); steps = np.diff(u)
    lsb = np.median(steps[steps > 0])
    vpp = np.median([r["peak_to_peak_v"] for r in d["rows"]]); noise = np.median([r["noise_rms_v"] for r in d["rows"]])
    print(f"{c:2d} wt%: distinct raw levels {len(u)}, ADC step {lsb*1e3:.1f} mV, median Vpp = {vpp/lsb:.1f} steps, noise RMS = {noise/lsb:.2f} steps")
