"""Upload edge-case files, run the full analysis on each and report what happened."""
import io, sys, time, zipfile
import httpx, openpyxl

API = sys.argv[1]
c = httpx.Client(base_url=API, timeout=300, headers={"Connection": "close"})
exp = c.post("/experiments", json={"name": "edge uploads"}).json()

def rows(n, f):
    return b"t,v\n" + b"\n".join(f(i).encode() for i in range(n))

cases = {
    "two_rows.csv": b"t,v\n0,1\n0.001,2\n",
    "nans.csv": rows(5000, lambda i: f"{i*0.004},{'nan' if i % 7 == 0 else (i % 50) / 50}"),
    "inf_flat.csv": rows(5000, lambda i: f"{i*0.004},{'inf' if i == 100 else 0.1}"),
    "all_zero.csv": rows(5000, lambda i: f"{i*0.004},0"),
    "constant_time.csv": rows(5000, lambda i: f"0,{(i % 25) / 25}"),
    "decreasing_time.csv": rows(5000, lambda i: f"{(5000 - i)*0.004},{(i % 25) / 25}"),
    "../../../../etc/cron.d/x.csv": rows(3000, lambda i: f"{i*0.004},{(i % 25) / 25}"),
    "a\x00b.csv": rows(3000, lambda i: f"{i*0.004},{(i % 25) / 25}"),
    "semicolon_comma_decimal.csv": b"t;v\n" + b"\n".join(f"{i*0.004:.3f};{(i % 25) / 25:.3f}".replace('.', ',').encode() for i in range(3000)),
    "huge_values.csv": rows(3000, lambda i: f"{i*0.004},{1e300 if i % 2 else -1e300}"),
}
for name, content in cases.items():
    r = c.post(f"/experiments/{exp['id']}/datasets", files={"file": (name, content, "text/csv")})
    line = f"{name!r:40} upload {r.status_code}"
    if r.status_code == 201:
        ds = r.json()
        line += f" status={ds['status']} stored_as={ds['original_filename']!r}"
        if ds["status"] == "ready":
            # analyse via the dataset's own experiment: make a one-dataset experiment per case
            e2 = c.post("/experiments", json={"name": f"edge {len(name)}"}).json()
            r2 = c.post(f"/experiments/{e2['id']}/datasets", files={"file": (name, content, "text/csv")}).json()
            j = c.post(f"/experiments/{e2['id']}/analyze")
            if j.status_code == 202:
                jid = j.json()["id"]
                for _ in range(120):
                    js = c.get(f"/jobs/{jid}").json()
                    if js["status"] in ("done", "failed"):
                        break
                    time.sleep(1)
                line += f" analysis={js['status']} {(js.get('error') or js.get('message') or '')[:110]}"
            else:
                line += f" analyze {j.status_code} {j.text[:100]}"
            for path in [f"/datasets/{r2['id']}/signal", f"/datasets/{r2['id']}/spectrum"]:
                rr = c.post(path, json={})
                if rr.status_code >= 500:
                    line += f" {path.split('/')[-1]} 500!"
    else:
        line += f" {r.text[:110]}"
    print(line, flush=True)

# A structurally valid workbook whose sheet XML expands to roughly 110 MB.
buf = io.BytesIO(); wb = openpyxl.Workbook(); wb.active.append(["t", "v"]); wb.save(buf)
src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
out = io.BytesIO()
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for item in src.infolist():
        data = src.read(item.filename)
        if item.filename == "xl/worksheets/sheet1.xml":
            head, tail = data.split(b"<sheetData>")[0], b"</sheetData></worksheet>"
            body = b'<row><c t="n"><v>0</v></c><c t="n"><v>1</v></c></row>' * 2_000_000
            data = head + b"<sheetData>" + body + tail
        z.writestr(item, data)
t0 = time.time()
r = c.post(f"/experiments/{exp['id']}/datasets", files={"file": ("bomb.xlsx", out.getvalue(), "application/octet-stream")})
print(f"valid-structure xlsx bomb ({len(out.getvalue())//1024} kB compressed): {r.status_code} in {time.time()-t0:.1f}s {r.text[:150]}")
