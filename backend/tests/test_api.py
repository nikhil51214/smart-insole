import time

import pytest

from tests.conftest import tektronix_csv


def _wait_job(client, job_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.2)
    raise AssertionError("job timeout")


def _make_experiment(client, tmp_path, comp, seed=0, amp=0.5):
    exp = client.post("/api/experiments", json={"name": f"Test {comp} wt%", "composition_wt_pct": comp, "sensor_id": "S1"}).json()
    f = tektronix_csv(tmp_path / f"s{comp}.csv", amp=amp, seed=seed)
    with f.open("rb") as fh:
        r = client.post(f"/api/experiments/{exp['id']}/datasets", files={"file": ("scope.csv", fh, "text/csv")},
                        data={"segment_mode": "first"})
    assert r.status_code == 201, r.text
    return exp, r.json()


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"


def test_experiment_crud_and_validation(client):
    r = client.post("/api/experiments", json={"name": "CRUD", "composition_wt_pct": 15})
    assert r.status_code == 201
    eid = r.json()["id"]
    assert client.get(f"/api/experiments/{eid}").json()["composition_wt_pct"] == 15
    assert client.patch(f"/api/experiments/{eid}", json={"notes": "hello"}).json()["notes"] == "hello"
    assert client.post("/api/experiments", json={"name": ""}).status_code == 422
    assert client.post("/api/experiments", json={"name": "x", "composition_wt_pct": 150}).status_code == 422
    assert client.delete(f"/api/experiments/{eid}").status_code == 204
    assert client.get(f"/api/experiments/{eid}").status_code == 404


def test_invalid_uploads(client, tmp_path):
    eid = client.post("/api/experiments", json={"name": "bad"}).json()["id"]
    r = client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 415
    r = client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.csv", b"", "text/csv")})
    assert r.status_code == 400
    r = client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.csv", b"a,b\nc,d\ne,f\n", "text/csv")})
    assert r.status_code == 422


def test_full_workflow(client, tmp_path):
    exp, ds = _make_experiment(client, tmp_path, 10)
    assert ds["status"] == "ready"
    assert ds["inspection"]["checks"]["n_segments"] == 2
    did = ds["id"]
    # mapping and analysis config
    r = client.put(f"/api/datasets/{did}/mapping", json={"time_column": "TIME", "value_column": "CH1", "sampling_interval_s": 0.004})
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert client.put(f"/api/datasets/{did}/mapping", json={"time_column": "NOPE", "value_column": "CH1"}).status_code == 422
    r = client.put(f"/api/datasets/{did}/analysis-config", json={"segment_mode": "first", "window_end_s": 35})
    assert r.status_code == 200
    assert client.put(f"/api/datasets/{did}/analysis-config", json={"segment_mode": "single", "segment_index": 5}).status_code == 422
    # signal + spectrum
    r = client.post(f"/api/datasets/{did}/signal", json={"steps": [{"type": "notch", "freq_hz": 50}], "max_points": 1000})
    assert r.status_code == 200 and len(r.json()["processed"]["t"]) <= 1000
    assert r.json()["range"][1] == pytest.approx(35, abs=0.01)
    r = client.post(f"/api/datasets/{did}/spectrum", json={"steps": [{"type": "notch"}]})
    assert r.status_code == 200 and r.json()["tap_frequency_hz"] == pytest.approx(8.0, rel=0.02)
    assert client.post(f"/api/datasets/{did}/signal/export", json={"end_s": 1}).text.count("\n") > 200
    # full analysis job
    job = client.post(f"/api/experiments/{exp['id']}/analyze").json()
    job = _wait_job(client, job["id"])
    assert job["status"] == "done", job
    fsid = job["result"]["feature_set_id"]
    taps = client.get(f"/api/datasets/{did}/taps/latest").json()
    assert taps["n_taps"] > 250 and len(taps["features"]) == taps["n_taps"]
    csv = client.get(f"/api/feature-sets/{fsid}/csv").text
    assert "peak_to_peak_v" in csv and csv.count("\n") > 250
    # interactive endpoints
    assert client.post(f"/api/datasets/{did}/taps/preview", json={"start_s": 2, "end_s": 6}).status_code == 200
    assert client.post(f"/api/feature-sets/{fsid}/anomaly", json={"method": "robust_z", "z_threshold": 5}).status_code == 200
    assert client.get(f"/api/feature-sets/{fsid}/pulses").status_code == 200
    d = client.post(f"/api/feature-sets/{fsid}/drift", json={}).json()
    assert d["analysis"]["stability"]["label"]
    c = client.post(f"/api/drift-models/{d['id']}/compensate", json={"method": "kalman"})
    assert c.status_code == 200 and "verdict" in c.json()["metrics"]
    # results persist and are visible on the experiment
    e = client.get(f"/api/experiments/{exp['id']}").json()
    assert e["latest"]["n_taps"] == taps["n_taps"]
    # download original is byte-identical to the uploaded file
    orig = (tmp_path / "s10.csv").read_bytes()
    assert client.get(f"/api/datasets/{did}/download").content == orig


def test_comparison_optimisation_report(client, tmp_path):
    ids = []
    for comp, amp in ((0, 0.2), (20, 0.4)):
        exp, _ = _make_experiment(client, tmp_path, comp, seed=comp, amp=amp)
        _wait_job(client, client.post(f"/api/experiments/{exp['id']}/analyze").json()["id"])
        ids.append(exp["id"])
    r = client.post("/api/comparison", json={"experiment_ids": ids, "weights": {"signal_strength": 1, "low_noise": 0}})
    assert r.status_code == 200
    body = r.json()
    assert body["ranking"][0]["metrics"]["median_peak_to_peak_v"] >= body["ranking"][-1]["metrics"]["median_peak_to_peak_v"]
    assert "does not establish" in body["caution"]
    r = client.post("/api/optimization", json={"target_metric": "median_peak_to_peak_v"})
    assert r.status_code == 200 and "limitation" in r.json()
    assert client.post("/api/reference-points", json={"composition_wt_pct": 10, "normalized_response": 1,
                                                      "citation": "short"}).status_code == 422
    rep = client.post("/api/reports", json={"experiment_ids": ids, "sections": ["experiment", "taps", "drift", "limitations"]}).json()
    for _ in range(100):
        st = client.get(f"/api/reports/{rep['id']}").json()
        if st["status"] in ("done", "failed"):
            break
        time.sleep(0.2)
    assert st["status"] == "done", st
    pdf = client.get(f"/api/reports/{rep['id']}/download")
    assert pdf.content[:4] == b"%PDF"


def test_synthetic_lab(client):
    r = client.post("/api/synthetic", json={"name": "t", "n_taps": 400, "noise_std_v": 0.03, "anomaly_probability": 0.01})
    assert r.status_code == 201 and r.json()["label"] == "SYNTHETIC"
    eid = r.json()["experiment_id"]
    exp = client.get(f"/api/experiments/{eid}").json()
    assert exp["is_synthetic"] and exp["name"].startswith("[SYNTHETIC]")
    ev = client.post(f"/api/synthetic/{eid}/evaluate").json()
    assert ev["tap_detection"]["f1"] > 0.95
    assert client.get(f"/api/synthetic/{eid}/preview").json()["label"] == "SYNTHETIC"


def test_gait_ingestion(client):
    assert "planned_models" in client.get("/api/gait/schema").json()
    ok = "time,L_heel,R_heel,L_HS\n" + "\n".join(f"{i/1000:.3f},0.1,0.2,0" for i in range(1500))
    r = client.post("/api/gait/datasets", files={"file": ("w.csv", ok.encode(), "text/csv")}, data={"name": "w"})
    assert r.status_code == 201 and r.json()["validation"]["ready_for_model_development"]
    bad = "time,foo\n" + "\n".join(f"{i/100:.2f},1" for i in range(100))
    r = client.post("/api/gait/datasets", files={"file": ("b.csv", bad.encode(), "text/csv")}, data={"name": "b"})
    assert r.status_code == 201 and not r.json()["validation"]["ready_for_model_development"]
    assert client.delete(f"/api/gait/datasets/{r.json()['id']}").status_code == 204


def test_settings_and_overview(client):
    assert client.put("/api/settings", json={"values": {"mains_frequency_hz": 60}}).json()["values"]["mains_frequency_hz"] == 60
    assert client.put("/api/settings", json={"values": {"mains_frequency_hz": 55}}).status_code == 422
    assert client.put("/api/settings", json={"values": {"bogus": 1}}).status_code == 422
    assert client.delete("/api/settings").json()["values"]["mains_frequency_hz"] == 50
    ov = client.get("/api/overview").json()
    assert "totals" in ov and "averages" in ov


def test_not_found(client):
    for path in ("/api/experiments/x", "/api/datasets/x", "/api/feature-sets/x/drift/latest", "/api/jobs/x", "/api/reports/x"):
        assert client.get(path).status_code == 404
