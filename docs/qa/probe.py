"""QA probe: end-to-end workflow plus failure, edge-case and security checks against a running API.

Usage: python probe.py http://localhost:8000/api ../../sample_data [results.json]
Run it against an empty database whose API has MAX_UPLOAD_MB=20 (the size-limit checks upload about 26 MB).
It creates, analyses and finally deletes its own records. Prints one line per check; any unexpected status fails.
"""
import io
import json
import sys
import time
import zipfile

import httpx

API = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8001/api"
DATA = sys.argv[2] if len(sys.argv) > 2 else "../../sample_data"
c = httpx.Client(base_url=API, timeout=300, headers={"Connection": "close"})
results = []


def check(name, resp, ok):
    ok_codes = ok if isinstance(ok, (set, tuple, list)) else {ok}
    passed = resp.status_code in ok_codes
    detail = ""
    try:
        body = resp.json()
        detail = json.dumps(body)[:160] if not passed or resp.status_code >= 400 else ""
    except Exception:  # noqa: BLE001
        detail = resp.text[:120] if not passed else ""
    results.append({"name": name, "status": resp.status_code, "expected": sorted(ok_codes), "pass": passed, "detail": detail})
    print(f"{'PASS' if passed else 'FAIL'} {resp.status_code} {name} {detail if not passed else ''}")
    return resp


def wait_job(job_id, limit=300):
    t0 = time.time()
    while time.time() - t0 < limit:
        j = c.get(f"/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(1)
    return {"status": "timeout"}


# ---------- 1. Fresh-database behaviour ----------
for path in ["/health", "/experiments", "/overview", "/reports", "/reference-points", "/gait/datasets", "/gait/schema",
             "/comparison/criteria", "/settings", "/jobs"]:
    check(f"empty db GET {path}", c.get(path), 200)
check("empty db optimisation latest is 204", c.get("/optimization/latest"), 204)
check("empty db comparison latest is 204", c.get("/comparison/latest"), 204)
check("comparison with no analysed experiments", c.post("/comparison", json={}), {409})
check("optimisation with no data", c.post("/optimization", json={}), {409})

# ---------- 2. Full workflow on a real recording ----------
exp = check("create experiment", c.post("/experiments", json={"name": "QA 10 wt%", "composition_wt_pct": 10}), 201).json()
EID = exp["id"]
with open(f"{DATA}/10wt_batio3.csv", "rb") as fh:
    ds = check("upload real CSV", c.post(f"/experiments/{EID}/datasets", files={"file": ("10wt_batio3.csv", fh, "text/csv")},
                                         data={"segment_mode": "first", "window_end_s": "200"}), 201).json()
DID = ds["id"]
check("dataset status ready", httpx.Response(200 if ds["status"] == "ready" else 500, json=ds), 200)
check("preview", c.get(f"/datasets/{DID}/preview"), 200)
dl = check("download original", c.get(f"/datasets/{DID}/download"), 200)
import hashlib  # noqa: E402
check("download is byte-identical (sha256)", httpx.Response(200 if hashlib.sha256(dl.content).hexdigest() == ds["sha256"] else 500), 200)
steps = [{"type": "mains_subtract", "freq_hz": 50, "harmonics": 4}, {"type": "baseline", "method": "rolling_median", "window_s": 1.0}]
check("signal view", c.post(f"/datasets/{DID}/signal", json={"steps": steps, "start_s": 0, "end_s": 10}), 200)
check("spectrum welch", c.post(f"/datasets/{DID}/spectrum", json={"steps": steps, "method": "welch", "seconds": 60}), 200)
check("spectrum fft", c.post(f"/datasets/{DID}/spectrum", json={"steps": steps, "method": "fft", "seconds": 60}), 200)
ex = check("signal CSV export", c.post(f"/datasets/{DID}/signal/export", json={"steps": steps, "start_s": 0, "end_s": 5}), 200)
check("export has header and rows", httpx.Response(200 if ex.text.count("\n") > 100 else 500), 200)
check("tap preview", c.post(f"/datasets/{DID}/taps/preview", json={"start_s": 20, "end_s": 26}), 200)
job = check("analyse experiment (background job)", c.post(f"/experiments/{EID}/analyze"), 202).json()
j = wait_job(job["id"])
check(f"analysis job finished ({j['status']})", httpx.Response(200 if j["status"] == "done" else 500, json=j), 200)
fs = check("taps latest", c.get(f"/datasets/{DID}/taps/latest"), 200).json()
FSID = fs["id"]
check("features CSV", c.get(f"/feature-sets/{FSID}/csv"), 200)
check("pulses", c.get(f"/feature-sets/{FSID}/pulses"), 200)
for m in ["isolation_forest", "lof", "robust_z"]:
    check(f"anomaly {m}", c.post(f"/feature-sets/{FSID}/anomaly", json={"method": m}), 200)
check("anomaly latest", c.get(f"/feature-sets/{FSID}/anomaly/latest"), 200)
dm = check("drift", c.post(f"/feature-sets/{FSID}/drift", json={}), 200).json()
DMID = dm["id"]
for m in ["moving_reference", "robust_normalization", "model_gain", "kalman"]:
    check(f"compensation {m}", c.post(f"/drift-models/{DMID}/compensate", json={"method": m}), {200, 422})
check("compensation latest", c.get(f"/drift-models/{DMID}/compensation/latest"), 200)
check("compensation compare", c.get(f"/drift-models/{DMID}/compensation/compare"), 200)
check("overview after analysis", c.get("/overview"), 200)
check("comparison with one experiment", c.post("/comparison", json={}), {200, 400, 422})
check("add reference point", c.post("/reference-points", json={"composition_wt_pct": 10, "normalized_response": 1, "citation": "QA citation for testing only"}), 201)
check("optimisation with one composition is refused", c.post("/optimization", json={}), {422})
syn = check("synthetic dataset", c.post("/synthetic", json={"n_taps": 300}), 201).json()
check("synthetic preview", c.get(f"/synthetic/{syn['experiment_id']}/preview"), 200)
check("synthetic evaluate", c.post(f"/synthetic/{syn['experiment_id']}/evaluate"), 200)
rep = check("create report", c.post("/reports", json={"title": "QA report", "experiment_ids": [EID]}), 202).json()
for _ in range(180):
    r = c.get(f"/reports/{rep['id']}").json()
    if r["status"] in ("ready", "done", "failed"):
        break
    time.sleep(1)
check(f"report generated ({r['status']})", httpx.Response(200 if r["status"] in ("ready", "done") else 500, json=r), 200)
pdf = check("report download", c.get(f"/reports/{rep['id']}/download"), 200)
check("report is a PDF", httpx.Response(200 if pdf.content[:5] == b"%PDF-" else 500), 200)

# ---------- 3. Not-found and malformed identifiers ----------
for path in ["/experiments/doesnotexist", "/datasets/doesnotexist", "/feature-sets/x/anomaly/latest", "/jobs/x",
             "/reports/x", "/reports/x/download", "/synthetic/x/preview", "/drift-models/x/compensation/latest",
             "/experiments/../../etc/passwd", "/datasets/%2e%2e%2fetc%2fpasswd/download"]:
    check(f"404 GET {path}", c.get(path), {404})
check("DELETE unknown experiment", c.delete("/experiments/nope"), 404)
check("DELETE unknown reference", c.delete("/reference-points/nope"), 404)
check("DELETE unknown gait", c.delete("/gait/datasets/nope"), 404)

# ---------- 4. Request validation ----------
check("experiment empty name", c.post("/experiments", json={"name": ""}), 422)
check("experiment composition > 100", c.post("/experiments", json={"name": "x", "composition_wt_pct": 101}), 422)
check("experiment wrong type", c.post("/experiments", json={"name": "x", "composition_wt_pct": "ten"}), 422)
check("NUL in experiment name", c.post("/experiments", json={"name": "a\x00b"}), 422)
check("NUL in settings value", c.put("/settings", json={"values": {"anomaly": {"method": "lof\x00"}}}), 422)
check("NUL in gait name", c.post("/gait/datasets", files={"file": ("g.csv", b"time,L_heel\n0,1\n", "text/csv")}, data={"name": "a\x00b"}), 422)
check("malformed JSON body", c.post("/experiments", content=b"{not json", headers={"content-type": "application/json"}), 422)
check("PATCH sensor_id 1000 chars", c.patch(f"/experiments/{EID}", json={"sensor_id": "s" * 1000}), {422})
check("PATCH notes 100k chars", c.patch(f"/experiments/{EID}", json={"notes": "n" * 100_000}), {422})
check("signal start > end", c.post(f"/datasets/{DID}/signal", json={"start_s": 50, "end_s": 10}), {400, 422})
check("signal window past end", c.post(f"/datasets/{DID}/signal", json={"start_s": 1e6, "end_s": 2e6}), {400, 422})
check("lowpass cutoff above Nyquist", c.post(f"/datasets/{DID}/signal", json={"steps": [{"type": "lowpass", "cutoff_hz": 1e6}], "end_s": 5}), {200, 400, 422})
check("notch above Nyquist", c.post(f"/datasets/{DID}/signal", json={"steps": [{"type": "notch", "freq_hz": 1e6}], "end_s": 5}), {200, 400, 422})
check("unknown filter type", c.post(f"/datasets/{DID}/signal", json={"steps": [{"type": "rm -rf"}]}), 422)
check("moving average window huge", c.post(f"/datasets/{DID}/signal", json={"steps": [{"type": "moving_average", "window_s": 1e9}], "end_s": 5}), {200, 400, 422})
check("tap preview end < start", c.post(f"/datasets/{DID}/taps/preview", json={"start_s": 30, "end_s": 20}), {400, 422})
check("anomaly contamination 0", c.post(f"/feature-sets/{FSID}/anomaly", json={"method": "isolation_forest", "contamination": 0}), {400, 422})
check("anomaly contamination 0.9", c.post(f"/feature-sets/{FSID}/anomaly", json={"method": "isolation_forest", "contamination": 0.9}), {400, 422})
check("anomaly unknown method", c.post(f"/feature-sets/{FSID}/anomaly", json={"method": "magic"}), 422)
check("drift window longer than recording", c.post(f"/feature-sets/{FSID}/drift", json={"window_s": 3000}), {200, 400, 422})
check("compensation unknown method", c.post(f"/drift-models/{DMID}/compensate", json={"method": "magic"}), 422)
check("mapping to missing column", c.put(f"/datasets/{DID}/mapping", json={"time_column": "nope", "value_column": "nope2"}), {400, 422})
check("analysis config segment 99", c.put(f"/datasets/{DID}/analysis-config", json={"segment_index": 99}), {400, 422})
check("analysis config end < start", c.put(f"/datasets/{DID}/analysis-config", json={"window_start_s": 100, "window_end_s": 10}), {400, 422})
check("preview rows = -5", c.get(f"/datasets/{DID}/preview", params={"rows": -5}), {422})
check("preview rows = 10^7", c.get(f"/datasets/{DID}/preview", params={"rows": 10_000_000}), {200, 422})
check("jobs limit = 10^9", c.get("/jobs", params={"limit": 1_000_000_000}), {422})
check("synthetic preview seconds 1e9", c.get(f"/synthetic/{syn['experiment_id']}/preview", params={"seconds": 1e9}), {422})
check("synthetic preview seconds -1", c.get(f"/synthetic/{syn['experiment_id']}/preview", params={"seconds": -1}), {422})
check("synthetic composition -50", c.post("/synthetic", json={"n_taps": 50, "composition_wt_pct": -50}), {422})
check("synthetic would need 10^10 samples", c.post("/synthetic", json={"n_taps": 50000, "tap_rate_hz": 0.11, "sampling_interval_s": 0.00006}), {422})
check("optimisation x_min > x_max", c.post("/optimization", json={"x_min": 30, "x_max": 10}), {400, 422})
check("reference point bad response", c.post("/reference-points", json={"composition_wt_pct": 10, "normalized_response": 9, "citation": "x" * 20}), 422)
check("reference point notes 1 MB", c.post("/reference-points", json={"composition_wt_pct": 10, "normalized_response": 1, "citation": "QA citation x", "notes": "n" * 1_000_000}), {422})
check("JSON body of 8 MB refused", c.post("/reference-points", json={"composition_wt_pct": 10, "normalized_response": 1, "citation": "QA citation x", "notes": "n" * 8_000_000}), {413})
check("report unknown experiment", c.post("/reports", json={"title": "x", "experiment_ids": ["nope"]}), {400, 404, 422})
check("report no experiments", c.post("/reports", json={"title": "x", "experiment_ids": []}), {400, 422})
check("report unknown section", c.post("/reports", json={"title": "x", "experiment_ids": [EID], "sections": ["evil"]}), {400, 422})
check("settings unknown key", c.put("/settings", json={"values": {"default_notch_hz": -1}}), {422})
check("settings wrong type inside section", c.put("/settings", json={"values": {"tap_detection": {"threshold_k": "abc"}}}), {422})
check("settings out of range", c.put("/settings", json={"values": {"anomaly": {"contamination": 0.9}}}), {422})
check("settings unknown key inside section", c.put("/settings", json={"values": {"drift": {"evil": 1}}}), {422})
check("settings bad preprocessing", c.put("/settings", json={"values": {"preprocessing": [{"type": "lowpass", "cutoff_hz": -3}]}}), {422})
check("settings mains true", c.put("/settings", json={"values": {"mains_frequency_hz": True}}), {422})
check("settings valid change", c.put("/settings", json={"values": {"tap_detection": {"threshold_k": 6}}}), {200})
check("analysis still works after settings change", c.post(f"/datasets/{DID}/taps/preview", json={"start_s": 20, "end_s": 26}), 200)
check("settings reset", c.delete("/settings"), 200)

# ---------- 5. Uploads ----------
def up(name, content, mime="text/csv", **form):
    return c.post(f"/experiments/{EID}/datasets", files={"file": (name, content, mime)}, data=form)

check("upload empty file", up("empty.csv", b""), 400)
check("upload .exe", up("evil.exe", b"MZ\x90\x00binary"), 415)
check("upload binary disguised as .csv", up("bin.csv", bytes(range(256)) * 40), {400, 415, 422})
check("upload text with no numbers", up("words.csv", b"a,b\nfoo,bar\nbaz,qux\n" * 50), {400, 415, 422})
check("upload single column", up("one.csv", b"v\n" + b"\n".join(str(i).encode() for i in range(2000))), {201, 400, 422})
check("upload two rows is refused with a reason", up("tiny.csv", b"t,v\n0,1\n0.001,2\n"), 422)
nan_csv = b"t,v\n" + b"\n".join(f"{i*0.004},{'nan' if i % 7 == 0 else (i % 50) / 50}".encode() for i in range(5000))
r = check("upload with NaNs", up("nans.csv", nan_csv), {201, 400, 422})
inf_csv = b"t,v\n" + b"\n".join(f"{i*0.004},{'inf' if i == 100 else 0.1}".encode() for i in range(5000))
check("upload with inf and flat signal", up("inf.csv", inf_csv), {201, 400, 422})
GOOD = b"t,v\n" + b"\n".join(f"{i*0.004:.3f},{(i % 25) / 25}".encode() for i in range(3000))
tr = check("upload path traversal filename", up("../../../../etc/cron.d/x.csv", GOOD), 201).json()
check("traversal name reduced to base name", httpx.Response(200 if tr.get("original_filename") == "x.csv" else 500, json=tr), 200)
check("upload NUL in filename", up("a\x00b.csv", GOOD), 201)
check("upload unicode filename", up("datos_ñ_测试.csv", b"t,v\n" + b"\n".join(f"{i*0.004},{i%9}".encode() for i in range(3000))), {201, 400, 422})
check("upload segment_mode invalid", up("seg.csv", b"t,v\n0,1\n0.004,2\n" * 500, segment_mode="bogus"), {400, 422})
check("upload window end < start", up("w.csv", b"t,v\n" + b"\n".join(f"{i*0.004},{i%9}".encode() for i in range(3000)), window_start_s="10", window_end_s="2"), {400, 422})
check("upload malformed xlsx", up("bad.xlsx", b"PK\x03\x04garbage" * 100, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), {400, 415, 422})
# a valid xlsx
buf = io.BytesIO()
try:
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(["t", "v"])
    for i in range(3000):
        ws.append([i * 0.004, (i % 31) / 31])
    wb.save(buf)
    check("upload valid xlsx", up("ok.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), 201)
except ImportError:
    pass
# zip bomb style xlsx (highly compressible large sheet)
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", "<Types/>")
    z.writestr("xl/worksheets/sheet1.xml", "<a>" + "0" * 200_000_000 + "</a>")
check(f"upload compressed-bomb xlsx ({len(zb.getvalue())//1024} kB)", up("bomb.xlsx", zb.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), {400, 413, 415, 422})
big = b"t,v\n" + b"0.000,0.1\n" * (2_600_000)  # about 26 MB
check(f"upload above limit with Content-Length ({len(big)//2**20} MB)", up("big.csv", big), 413)
def gen():
    for _ in range(26):
        yield b"0.000,0.1\n" * 104_858
boundary = "qaboundary"
def multipart_stream():
    yield (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"chunked.csv\"\r\n"
           f"Content-Type: text/csv\r\n\r\nt,v\n").encode()
    yield from gen()
    yield f"\r\n--{boundary}--\r\n".encode()
r = c.post(f"/experiments/{EID}/datasets", content=multipart_stream(), headers={"content-type": f"multipart/form-data; boundary={boundary}"})
check("chunked upload above limit (no Content-Length)", r, 413)
check("gait upload name 1000 chars", c.post("/gait/datasets", files={"file": ("g.csv", b"time,L_heel\n0,1\n0.01,2\n", "text/csv")}, data={"name": "n" * 1000}), 422)
buf2 = io.BytesIO(); wb2 = openpyxl.Workbook(); wb2.active.append(["t", "v"]); wb2.save(buf2)
src = zipfile.ZipFile(io.BytesIO(buf2.getvalue())); out = io.BytesIO()
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for item in src.infolist():
        data = src.read(item.filename)
        if item.filename == "xl/worksheets/sheet1.xml":
            data = data.split(b"<sheetData>")[0] + b"<sheetData>" + b'<row><c t="n"><v>0</v></c><c t="n"><v>1</v></c></row>' * 2_000_000 + b"</sheetData></worksheet>"
        z.writestr(item, data)
t0 = time.time()
r = check(f"valid-structure xlsx bomb ({len(out.getvalue())//1024} kB) refused", up("bomb2.xlsx", out.getvalue(), "application/octet-stream"), 422)
check(f"bomb refused quickly ({time.time()-t0:.1f} s)", httpx.Response(200 if time.time() - t0 < 5 else 500), 200)
check("gait upload missing name", c.post("/gait/datasets", files={"file": ("g.csv", b"a,b\n1,2\n", "text/csv")}), 422)
check("gait upload bad schema", c.post("/gait/datasets", files={"file": ("g.csv", b"a,b\n1,2\n", "text/csv")}, data={"name": "g"}), {400, 422})

# ---------- 6. Security headers and CORS ----------
r = c.options("/experiments", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
check("CORS preflight from foreign origin not allowed", httpx.Response(200 if "access-control-allow-origin" not in r.headers else 500), 200)
r = c.get("/experiments", headers={"Origin": "http://localhost:3000"})
check("CORS allowed origin echoed", httpx.Response(200 if r.headers.get("access-control-allow-origin") == "http://localhost:3000" else 500), 200)
results.append({"name": "info: API response headers", "status": 0, "pass": True, "detail": dict(r.headers)})
for h in ["x-content-type-options", "x-frame-options", "referrer-policy"]:
    check(f"security header {h}", httpx.Response(200 if h in r.headers else 500), 200)
check("no credentials allowed cross-origin", httpx.Response(200 if r.headers.get("access-control-allow-credentials") != "true" else 500), 200)

# ---------- 7. Deletion and cascade ----------
check("delete report", c.delete(f"/reports/{rep['id']}"), 204)
check("deleted report is gone", c.get(f"/reports/{rep['id']}"), 404)
check("delete experiment (cascade)", c.delete(f"/experiments/{EID}"), 204)
check("dataset gone after cascade", c.get(f"/datasets/{DID}"), 404)
check("feature set gone after cascade", c.get(f"/feature-sets/{FSID}/anomaly/latest"), 404)

fails = [r for r in results if not r["pass"]]
print(json.dumps({"total": len(results), "failed": len(fails), "failures": fails}, indent=1)[:6000])
json.dump(results, open(sys.argv[3] if len(sys.argv) > 3 else "probe_results.json", "w"), indent=1)
