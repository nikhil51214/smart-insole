import numpy as np
import pytest

from app.anomaly.detector import run_anomaly_detection
from app.drift.analysis import analyse_drift, fit_drift_models
from app.drift.compensation import compensate
from app.ml.synthetic import generate
from app.optimization.gp import run_optimization
from app.signal_processing.filters import apply_pipeline
from app.signal_processing.taps import detect_taps, extract_features

FS = 250.0


def _rows(**kw):
    g = generate({"n_taps": 1200, "noise_std_v": 0.02, **kw})
    y, _ = apply_pipeline(g["v"], FS, [{"type": "notch", "freq_hz": 50}, {"type": "baseline", "window_s": 1}])
    return g, extract_features(y, FS, detect_taps(y, FS))


@pytest.mark.parametrize("method", ["isolation_forest", "lof", "robust_z"])
def test_anomaly_methods_find_injected_spikes(method):
    g, rows = _rows(anomaly_probability=0.01, anomaly_amplitude_v=3.0, seed=11, drift_pct=0)
    res = run_anomaly_detection(rows, {"method": method, "contamination": 0.02})
    spikes = np.array(g["truth"]["spike_times_s"])
    assert len(spikes) > 0
    flagged = np.array([rows[i]["t_peak_s"] for i, f in enumerate(res["flags"]) if f])
    found = [np.min(np.abs(flagged - s)) < 0.09 for s in spikes] if len(flagged) else [False]
    assert np.mean(found) >= 0.6
    assert "physical inspection" in res["report"]["caution"]
    assert len(res["scores"]) == len(rows)


def test_anomaly_requires_enough_taps():
    with pytest.raises(ValueError):
        run_anomaly_detection([{"peak_to_peak_v": 1.0}] * 5)


def test_exponential_drift_recovered():
    rng = np.random.default_rng(0)
    t = np.sort(rng.uniform(0, 500, 4000))
    v = 0.5 + 0.1 * np.exp(-t / 80) + rng.normal(0, 0.02, len(t))
    fit = fit_drift_models(t, v, n_boot=60)
    assert fit["selected_model"] == "exponential"
    s = fit["summary"]
    assert s["tau_s"] == pytest.approx(80, rel=0.3)
    assert s["stabilized_amplitude"] == pytest.approx(0.5, abs=0.01)
    lo, hi = s["ci95"]["tau_s"]
    assert lo < 80 < hi * 1.2
    assert s["direction"].startswith("settling")


def test_constant_signal_is_stable():
    rng = np.random.default_rng(1)
    t = np.sort(rng.uniform(0, 400, 3000))
    v = 0.4 + rng.normal(0, 0.02, len(t))
    res = analyse_drift(t, v, n_boot=40)
    assert res["fit"]["selected_model"] == "constant"
    assert res["stability"]["label"] == "stable"
    assert "force" in res["limitation"]


def test_compensation_is_judged_on_held_out_data():
    rng = np.random.default_rng(2)
    t = np.sort(rng.uniform(0, 500, 4000))
    v = 0.5 * (1 + 0.25 * (1 - np.exp(-t / 120))) * (1 + rng.normal(0, 0.03, len(t)))
    causal = compensate(t, v, "moving_reference")
    m = causal["metrics"]
    # causal methods flatten any slow change by construction, so they can never be declared validated
    assert m["improves_stability"] is None
    assert "by construction" in m["verdict"]
    assert 0.8 <= m["tap_to_tap_variability_ratio_held_out"] <= 1.25
    assert abs(m["held_out"]["after"]["slope_pct_per_100s"]) < abs(m["held_out"]["before"]["slope_pct_per_100s"])
    # a drift model fitted on the calibration half only is a genuine out-of-sample test
    mg = compensate(t, v, "model_gain", model="exponential")["metrics"]
    assert mg["held_out_drift_significant"] is True
    assert mg["validation_level"] == "extrapolation to held-out data"
    # a constant signal must not be reported as improved
    flat = compensate(t, 0.5 * (1 + rng.normal(0, 0.03, len(t))), "moving_reference")
    assert flat["metrics"]["improves_stability"] is False
    assert "not needed" in flat["metrics"]["verdict"]


def test_kalman_reports_assumption_checks():
    rng = np.random.default_rng(3)
    t = np.sort(rng.uniform(0, 300, 2400))
    v = 0.5 * (1 - 0.1 * t / 300) * (1 + rng.normal(0, 0.03, len(t)))
    m = compensate(t, v, "kalman")["metrics"]
    assert "assumptions_reasonable" in m["info"]


def test_gp_optimisation_limits_and_suggestion():
    obs = [{"composition_wt_pct": c, "value": v} for c, v in ((0, 0.2), (10, 0.66), (20, 0.15), (30, 0.36))]
    r = run_optimization(obs)
    assert 0 <= r["suggested_next_composition_wt_pct"] <= 40
    assert all(abs(r["suggested_next_composition_wt_pct"] - c) >= 1 for c in (0, 10, 20, 30))
    assert "4 independent" in r["limitation"]
    assert len(r["mean"]) == len(r["grid"]) == len(r["upper95"])
