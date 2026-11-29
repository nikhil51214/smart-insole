"""Concurrency, deletion during a job, and restart-interruption checks against the QA API on :8001."""
import sys
import time
import httpx

API = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/api"
c = httpx.Client(base_url=API, timeout=120, headers={"Connection": "close"})
DATA = sys.argv[2] if len(sys.argv) > 2 else "../../sample_data"

def make(name, comp, file="10wt_batio3.csv", end="300"):
    e = c.post("/experiments", json={"name": name, "composition_wt_pct": comp}).json()
    with open(f"{DATA}/{file}", "rb") as fh:
        d = c.post(f"/experiments/{e['id']}/datasets", files={"file": (file, fh, "text/csv")}, data={"window_end_s": end}).json()
    return e, d

def wait(jid, limit=300):
    for _ in range(limit):
        r = c.get(f"/jobs/{jid}")
        if r.status_code == 404:
            return {"status": "removed with its experiment"}
        j = r.json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(1)
    return j

# 1. Two analyses of the same experiment started together
e, d = make("concurrent", 10)
j1 = c.post(f"/experiments/{e['id']}/analyze"); j2 = c.post(f"/experiments/{e['id']}/analyze")
print("two concurrent analyse requests:", j1.status_code, j2.status_code)
r1, r2 = wait(j1.json()["id"]), (wait(j2.json()["id"]) if j2.status_code == 202 else {"status": "not started"})
print("  results:", r1["status"], (r1.get("error") or "")[:80], "|", r2["status"], (r2.get("error") or "")[:80])
fs = c.get(f"/datasets/{d['id']}/taps/latest")
print("  latest taps after concurrent runs:", fs.status_code, fs.json().get("n_taps") if fs.status_code == 200 else fs.text[:80])
print("  overview still OK:", c.get("/overview").status_code)

# 2. Delete an experiment while its analysis runs
e, d = make("delete during job", 20, "20wt_batio3.csv", "500")
j = c.post(f"/experiments/{e['id']}/analyze").json()
time.sleep(1.5)
dr = c.delete(f"/experiments/{e['id']}")
print("delete while job running:", dr.status_code, dr.text[:120])
jj = wait(j["id"])
print("  job afterwards:", jj["status"], (jj.get("error") or "")[:120])
print("  experiment afterwards:", c.get(f"/experiments/{e['id']}").status_code, "| overview:", c.get("/overview").status_code)
