from common import *
db, real = load_real()
for c, d in sorted(real.items()):
    insp = d["ds"].inspection
    segs = insp.get("segments") or []
    dt = insp.get("sampling_interval_s")
    print(c, "header dt", dt, [(s.get("n_samples"), round(s.get("t_start", 0), 2), round(s.get("t_end", 0), 2),
           round((s.get("t_end", 0) - s.get("t_start", 0)) / max(1, s.get("n_samples", 1) - 1) / dt, 4) if dt else None) for s in segs])
