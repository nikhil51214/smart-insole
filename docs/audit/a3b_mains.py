from common import *
from scipy import signal as ss
db, real = load_real()
for c, d in sorted(real.items()):
    v, fs = d["sig"].v, d["sig"].fs
    seg = int(60 * fs); fpk = []
    for a in range(0, len(v) - seg, seg):
        f, P = ss.welch(v[a:a+seg], fs=fs, nperseg=seg)
        m = (f > 49) & (f < 51); fpk.append(f[m][np.argmax(P[m])])
    print(f"{c:2d} wt%: mains peak per 60 s block = {np.round(fpk, 3)} Hz")
