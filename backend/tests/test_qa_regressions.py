"""Regression tests for defects found in the clean-environment QA pass (see docs/PRODUCTION_READINESS.md)."""
import io
import time
import zipfile

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient as StarletteClient

from app.core.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from tests.conftest import tektronix_csv


def _wait_job(client, job_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.2)
    raise AssertionError("job timeout")


def _csv(n=3000):
    return b"t,v\n" + b"\n".join(f"{i * 0.004:.3f},{(i % 25) / 25}".encode() for i in range(n))


# ---- request validation ----------------------------------------------------------------------------------------------

def test_experiment_update_respects_column_lengths(client):
    eid = client.post("/api/experiments", json={"name": "len"}).json()["id"]
    assert client.patch(f"/api/experiments/{eid}", json={"sensor_id": "s" * 101}).status_code == 422
    assert client.patch(f"/api/experiments/{eid}", json={"notes": "n" * 5001}).status_code == 422
    assert client.patch(f"/api/experiments/{eid}", json={"sensor_id": "S-1"}).status_code == 200


def test_nul_characters_are_rejected(client):
    assert client.post("/api/experiments", json={"name": "a\x00b"}).status_code == 422
    assert client.put("/api/settings", json={"values": {"anomaly": {"method": "lof\x00"}}}).status_code == 422
    r = client.post("/api/gait/datasets", files={"file": ("g.csv", b"time,L_heel\n0,1\n", "text/csv")}, data={"name": "a\x00b"})
    assert r.status_code == 422


@pytest.mark.parametrize("values", [
    {"unknown_key": 1},
    {"tap_detection": {"threshold_k": "abc"}},
    {"tap_detection": {"accept_false_rate": 2}},
    {"anomaly": {"contamination": 0.9}},
    {"drift": {"evil": 1}},
    {"preprocessing": [{"type": "lowpass", "cutoff_hz": -3}]},
    {"preprocessing": "not a list"},
    {"mains_frequency_hz": True},
    {"mains_frequency_hz": 55},
])
def test_invalid_settings_are_refused(client, values):
    assert client.put("/api/settings", json={"values": values}).status_code == 422


def test_valid_settings_are_saved_and_reset(client):
    r = client.put("/api/settings", json={"values": {"tap_detection": {"threshold_k": 6}}})
    assert r.status_code == 200 and r.json()["values"]["tap_detection"]["threshold_k"] == 6
    assert client.delete("/api/settings").json()["values"]["tap_detection"]["threshold_k"] == 5.0


def test_bounded_query_parameters(client, tmp_path):
    assert client.get("/api/jobs", params={"limit": 10**9}).status_code == 422
    eid = client.post("/api/experiments", json={"name": "q"}).json()["id"]
    ds = client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.csv", _csv(), "text/csv")}).json()
    assert client.get(f"/api/datasets/{ds['id']}/preview", params={"rows": -5}).status_code == 422
    assert client.get(f"/api/datasets/{ds['id']}/preview", params={"rows": 10**7}).status_code == 422
    assert len(client.get(f"/api/datasets/{ds['id']}/preview", params={"rows": 5}).json()["rows"]) == 5


def test_synthetic_request_size_is_capped(client):
    r = client.post("/api/synthetic", json={"n_taps": 50000, "tap_rate_hz": 0.11, "sampling_interval_s": 0.00006})
    assert r.status_code == 422 and "samples" in r.text
    assert client.post("/api/synthetic", json={"n_taps": 50, "composition_wt_pct": -5}).status_code == 422


def test_optimisation_range_and_minimum_data(client):
    assert client.post("/api/optimization", json={"x_min": 30, "x_max": 10}).status_code == 422
    from app.optimization.gp import run_optimization
    with pytest.raises(ValueError, match="two measured compositions"):
        run_optimization([{"composition_wt_pct": 10, "value": 0.5, "n_recordings": 1, "experiment_ids": ["a"]}])
    with pytest.raises(ValueError, match="not positive"):
        run_optimization([{"composition_wt_pct": 10, "value": -2, "n_recordings": 1, "experiment_ids": ["a"]},
                          {"composition_wt_pct": 20, "value": -3, "n_recordings": 1, "experiment_ids": ["b"]}],
                         references=[{"composition_wt_pct": 15, "normalized_response": 1.0, "citation": "x"}])


def test_latest_results_are_204_when_none_exist(client):
    from app.database.session import SessionLocal
    from app.models import MaterialComparison, OptimizationRecommendation
    with SessionLocal() as db:
        db.query(OptimizationRecommendation).delete()
        db.query(MaterialComparison).delete()
        db.commit()
    assert client.get("/api/optimization/latest").status_code == 204
    assert client.get("/api/comparison/latest").status_code == 204


# ---- uploads ---------------------------------------------------------------------------------------------------------

def test_upload_form_fields_are_validated(client):
    eid = client.post("/api/experiments", json={"name": "form"}).json()["id"]
    up = lambda **form: client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.csv", _csv(), "text/csv")}, data=form)  # noqa: E731
    assert up(segment_mode="bogus").status_code == 422
    assert up(window_start_s="10", window_end_s="2").status_code == 422
    assert up(segment_mode="concatenate", window_start_s="0", window_end_s="5").status_code == 201


def test_too_short_recording_is_refused_with_a_reason(client):
    eid = client.post("/api/experiments", json={"name": "short"}).json()["id"]
    r = client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.csv", b"t,v\n0,1\n0.001,2\n", "text/csv")})
    assert r.status_code == 422 and "at least 500" in r.json()["detail"]


def test_unsafe_file_names_are_neutralised(client):
    eid = client.post("/api/experiments", json={"name": "names"}).json()["id"]
    for name, expected in [("../../../../etc/cron.d/x.csv", "x.csv"), ("a\x00b.csv", "a_00b.csv")]:
        r = client.post(f"/api/experiments/{eid}/datasets", files={"file": (name, _csv(), "text/csv")})
        assert r.status_code == 201 and r.json()["original_filename"] == expected


def _xlsx_bomb(rows: int) -> bytes:
    import openpyxl
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    wb.active.append(["t", "v"])
    wb.save(buf)
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = (data.split(b"<sheetData>")[0] + b"<sheetData>"
                        + b'<row><c t="n"><v>0</v></c><c t="n"><v>1</v></c></row>' * rows + b"</sheetData></worksheet>")
            z.writestr(item, data)
    return out.getvalue()


def test_excel_decompression_bomb_is_refused_quickly(client):
    eid = client.post("/api/experiments", json={"name": "bomb"}).json()["id"]
    data = _xlsx_bomb(200_000)  # about 11 MB of XML from a few tens of kB
    t0 = time.time()
    r = client.post(f"/api/experiments/{eid}/datasets", files={"file": ("b.xlsx", data, "application/octet-stream")})
    assert r.status_code == 422 and "expands" in r.json()["detail"]
    assert time.time() - t0 < 5


def test_deleting_an_experiment_removes_its_upload_folder(client):
    from app.core.config import get_settings
    eid = client.post("/api/experiments", json={"name": "cleanup"}).json()["id"]
    assert client.post(f"/api/experiments/{eid}/datasets", files={"file": ("a.csv", _csv(), "text/csv")}).status_code == 201
    folder = get_settings().upload_dir / eid
    assert folder.is_dir()
    assert client.delete(f"/api/experiments/{eid}").status_code == 204
    assert not folder.exists()


def test_upload_parsing_runs_off_the_event_loop():
    import inspect
    from app.api import datasets
    src = inspect.getsource(datasets.upload_dataset)
    assert "run_in_threadpool(_store_upload" in src and "_inspect_and_map" not in src


# ---- analysis errors -------------------------------------------------------------------------------------------------

def test_failed_job_reports_a_reason_without_traceback(client, tmp_path):
    exp = client.post("/api/experiments", json={"name": "window", "composition_wt_pct": 5}).json()
    f = tektronix_csv(tmp_path / "w.csv")
    with f.open("rb") as fh:
        ds = client.post(f"/api/experiments/{exp['id']}/datasets", files={"file": ("w.csv", fh, "text/csv")}).json()
    assert client.put(f"/api/datasets/{ds['id']}/analysis-config",
                      json={"segment_mode": "first", "window_start_s": 0, "window_end_s": 1}).status_code == 200
    job = client.post(f"/api/experiments/{exp['id']}/analyze").json()
    j = _wait_job(client, job["id"])
    assert j["status"] == "failed"
    assert "at least 500" in j["error"] and "Traceback" not in (j["message"] or "") and 'File "' not in j["error"]


def test_public_error_hides_internals_in_production():
    from app.core.config import get_settings
    from app.core.errors import public_error
    s = get_settings()
    old = s.environment
    try:
        s.environment = "production"
        msg = public_error(KeyError("secret_column"))
        assert msg.startswith("Internal error (reference ") and "secret_column" not in msg
        assert public_error(ValueError("Window too short.")) == "Window too short."
    finally:
        s.environment = old


# ---- middleware ------------------------------------------------------------------------------------------------------

async def _echo(request: Request):
    body = await request.body()
    return JSONResponse({"n": len(body)})


def _limited_app():
    app = Starlette(routes=[Route("/up", _echo, methods=["POST"])])
    return SecurityHeadersMiddleware(BodySizeLimitMiddleware(app, upload_limit_bytes=1024, json_limit_bytes=2048))


def test_body_limit_by_content_length_and_by_stream():
    c = StarletteClient(_limited_app())
    assert c.post("/up", content=b"x" * 1000, headers={"content-type": "application/json"}).status_code == 200
    assert c.post("/up", content=b"x" * 5000, headers={"content-type": "application/json"}).status_code == 413

    def chunks():
        for _ in range(10):
            yield b"y" * 1000
    r = c.post("/up", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413
    # multipart gets the upload limit plus an allowance for boundaries
    assert c.post("/up", content=b"z" * (1024 + 512), headers={"content-type": "multipart/form-data; boundary=b"}).status_code == 200


def test_security_headers_and_cors(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    for h in ("x-content-type-options", "x-frame-options", "referrer-policy"):
        assert h in r.headers
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert r.headers.get("access-control-allow-credentials") != "true"
    pre = client.options("/api/experiments", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in pre.headers


def test_comparison_metrics_carry_error_bar_bounds():
    # the comparison bar charts draw the interquartile range of per-tap values and the drift change's 95% interval
    import numpy as np

    from app.services.comparison import experiment_metrics

    rng = np.random.default_rng(0)
    vpp = rng.uniform(0.2, 0.6, 200)
    rows = [{"peak_to_peak_v": v, "positive_peak_v": v * 0.4, "negative_peak_v": -v * 0.6, "energy_v2s": v ** 2 * 1e-3,
             "noise_rms_v": 0.02, "snr_db": 15.0} for v in vpp]
    m = experiment_metrics(rows, {"window_change": {"pct": -8.0, "ci95": [-10.0, -6.0]}}, None, None)
    for k in ("median_peak_to_peak_v", "median_positive_peak_v", "median_negative_peak_v", "median_energy_v2s",
              "median_noise_rms_v", "median_tap_snr_db"):
        assert m[f"{k}_q25"] <= m[k] <= m[f"{k}_q75"], k
    assert np.isclose(m["median_peak_to_peak_v_q25"], np.percentile(vpp, 25))
    assert (m["drift_pct_ci_lo"], m["drift_pct_ci_hi"]) == (-10.0, -6.0)
    no_ci = experiment_metrics(rows, {"window_change": {"pct": None}}, None, None)
    assert no_ci["drift_pct_ci_lo"] is None and no_ci["drift_pct_ci_hi"] is None
