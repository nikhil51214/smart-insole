from common import *
from app.services.signals import load_table
from app.signal_processing.io import segments_from_time
db, real = load_real()
for c, d in sorted(real.items()):
    tbl = load_table(d["ds"]); m = d["ds"].column_mapping
    t = tbl.frame[m["time_column"]].to_numpy(float); v = tbl.frame[m["value_column"]].to_numpy(float)
    segs = segments_from_time(t)
    if len(segs) >= 2:
        (a0, a1), (b0, b1) = segs[0], segs[1]
        n = min(a1 - a0, b1 - b0)
        x, y = v[a0:a0 + n], v[b0:b0 + n]
        print(f"{c:2d} wt%: segment lengths {a1-a0}, {b1-b0}; identical samples {np.mean(x == y)*100:.1f}%; corr {np.corrcoef(x, y)[0,1]:+.3f}")
