import importlib.util, sys
from common import *
spec = importlib.util.spec_from_file_location("bsa_mod", __import__("os").path.join(__import__("os").path.dirname(__file__), "a8_bsa.py"))
src = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "a8_bsa.py")).read().split('print("Synthetic validation')[0]
exec(src)
db, real = load_real()
for c in (10, 30):
    d = real[c]; sig = d["sig"]; fs = sig.fs; v = sig.v
    y, _ = apply_pipeline(v, fs, DEFAULT_TAP_PIPELINE)
    det = detect_taps(y, fs, {}); pk = det.peaks / fs
    ct = clock_times(pk, len(y) / fs, det.tap_rate_hz)
    j = np.clip(np.searchsorted(ct, pk), 1, len(ct) - 1); near = np.where(np.abs(ct[j-1]-pk) < np.abs(ct[j]-pk), ct[j-1], ct[j])
    res = (pk - near) * 1e3
    blocks = np.arange(0, pk.max(), 50)
    print(f"{c} wt%: timing residual SD per 50 s block (ms):", [round(float(np.std(res[(pk>=b)&(pk<b+50)])),1) for b in blocks])
    # realigned BSA: each cycle aligned on its own extreme within +/-2 samples of the clock
    T = int(fs / det.tap_rate_hz); a0, b0 = int(0.3*T), int(0.7*T)
    out = []
    for s in np.arange(0, ct.max(), 10):
        segs = []
        for cc in ct[(ct >= s) & (ct < s + 10)]:
            i = int(round(cc * fs))
            if i - a0 - 2 < 0 or i + b0 + 2 > len(y): continue
            w = y[i-2:i+3]; i2 = i - 2 + int(np.argmax(w if det.polarity == "positive" else -w))
            segs.append(y[i2-a0:i2+b0])
        if len(segs) > 20: out.append((s+5, np.ptp(np.mean(segs, axis=0))))
    out = np.array(out)
    f, l = out[out[:,0] <= 55, 1].mean(), out[out[:,0] >= out[:,0].max()-50, 1].mean()
    print(f"   realigned BSA drift {(l/f-1)*100:+.1f}%; BSA Vpp per 50 s:", np.round([out[(out[:,0]>=b)&(out[:,0]<b+50),1].mean()*1e3 for b in blocks]).tolist())
