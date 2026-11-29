"""Regression tests for issues found in the ML audit (see docs/ML_VALIDATION_REPORT.md)."""
import numpy as np

from app.anomaly.detector import run_anomaly_detection
from app.drift.compensation import _kalman_fit, compensate
from app.ml.synthetic import generate
from app.optimization.gp import run_optimization
from app.signal_processing.filters import apply_pipeline
from app.signal_processing.spectral import snr_metrics
from app.signal_processing.taps import amplitude_diagnostics, detect_taps, extract_features

BASE = [{"type": "baseline", "method": "rolling_median", "window_s": 1.0}]


def _taps(v, fs, steps, rate=8.0):
    y, _ = apply_pipeline(v, fs, steps)
    det = detect_taps(y, fs, {"tap_rate_hz": rate})
    return y, det, extract_features(y, fs, det)


def test_periodic_mode_rarely_accepts_pure_noise():
    # 2 ms sampling, 31.6 mV noise, no pulses: a fixed 3-sigma rule accepted about 9% of cycles as taps
    g = generate(dict(n_taps=2000, sampling_interval_s=0.002, pulse_amplitude_v=0.0, noise_std_v=0.0316,
                      interference_amp_v=0.0, anomaly_probability=0.0, drift_pct=0.0, seed=1))
    _, det, rows = _taps(g["v"], 500.0, BASE)
    assert len(rows) / 2000 < 0.03


def test_mains_subtraction_preserves_narrow_pulses():
    p = dict(n_taps=800, sampling_interval_s=0.002, pulse_amplitude_v=0.5, noise_std_v=0.01, interference_amp_v=0.05,
             interference_freq_hz=50.2, anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, pulse_width_ms=3.0, seed=5)
    g = generate(p)
    steps = [{"type": "mains_subtract", "freq_hz": 50, "harmonics": 4}] + BASE
    _, _, rows = _taps(g["v"], 500.0, steps)
    bias = np.median([r["peak_to_peak_v"] for r in rows]) / (0.5 * 1.45) - 1
    assert abs(bias) < 0.05
    y = apply_pipeline(g["v"], 500.0, steps[:1])[0]
    t = np.arange(len(y)) / 500.0
    X = np.column_stack([np.cos(2 * np.pi * 50.2 * t), np.sin(2 * np.pi * 50.2 * t)])
    coef, *_ = np.linalg.lstsq(X, y - y.mean(), rcond=None)
    assert np.hypot(*coef) < 0.02 * 0.05          # interference amplitude reduced by more than 34 dB


def test_noise_floor_diagnostic_flags_weak_recordings():
    for amp, expect in ((0.06, True), (0.6, False)):
        g = generate(dict(n_taps=800, sampling_interval_s=0.002, pulse_amplitude_v=amp, noise_std_v=0.03, interference_amp_v=0.0,
                          anomaly_probability=0.0, drift_pct=0.0, seed=4))
        y, det, rows = _taps(g["v"], 500.0, BASE)
        d = amplitude_diagnostics(y, 500.0, rows, det)
        assert d["noise_dominated"] is expect


def test_causal_compensation_cannot_claim_to_fix_a_real_force_change():
    rng = np.random.default_rng(7)
    t = np.sort(rng.uniform(0, 500, 4000))
    v = 0.6 * np.where(t > 300, 0.9, 1.0) * (1 + rng.normal(0, 0.05, len(t)))   # genuine 10% force drop, sensor unchanged
    for method in ("moving_reference", "kalman", "robust_normalization"):
        assert compensate(t, v, method)["metrics"]["improves_stability"] is not True


def test_kalman_parameters_use_calibration_segment_only():
    rng = np.random.default_rng(8)
    y = np.log(0.5 + rng.normal(0, 0.02, 2000))
    mask = np.arange(2000) < 1000
    y2 = y.copy()
    y2[~mask] += np.linspace(0, 0.5, 1000)          # change only the held-out half
    assert _kalman_fit(y, mask)["q"] == _kalman_fit(y2, mask)["q"]


def test_insignificant_held_out_drift_is_not_scored():
    rng = np.random.default_rng(9)
    t = np.sort(rng.uniform(0, 500, 4000))
    v = 0.5 * np.where(t < 250, 1 + 0.2 * t / 250, 1.2) * (1 + rng.normal(0, 0.05, len(t)))   # drift then flat
    m = compensate(t, v, "model_gain", model="linear")["metrics"]
    assert m["held_out_drift_significant"] is False
    assert m["improves_stability"] is None


def test_anomaly_rate_is_not_driven_by_slow_drift_and_is_labelled():
    rng = np.random.default_rng(10)
    n = 3000
    t = np.arange(n) / 8.0
    vpp = 0.4 * (1 + 0.5 * t / t.max()) * (1 + rng.normal(0, 0.05, n))   # strong drift, no real anomalies
    rows = [{"tap_index": i, "t_peak_s": float(t[i]), "positive_peak_v": float(0.6 * vpp[i]), "negative_peak_v": float(-0.4 * vpp[i]),
             "peak_to_peak_v": float(vpp[i]), "pulse_width_ms": float(4 + rng.normal(0, 0.3)), "pulse_duration_ms": float(30 + rng.normal(0, 2)),
             "energy_v2s": float(1e-4 * vpp[i] ** 2), "pos_neg_ratio": 1.5, "local_baseline_v": float(rng.normal(0, 1e-3)),
             "noise_rms_v": float(0.02 + abs(rng.normal(0, 1e-3))), "snr_db": float(20 + rng.normal(0, 1)), "rise_time_ms": None}
            for i in range(n)]
    rep = run_anomaly_detection(rows)["report"]
    flags = np.array(run_anomaly_detection(rows)["flags"])
    last_tenth = flags[int(0.9 * n):].sum() / max(1, flags.sum())
    assert last_tenth < 0.4
    assert rep["fraction_set_by_contamination"] is True
    assert "robust_z_rate" in rep


def test_spectral_snr_of_pure_noise_is_not_positive_biased():
    rng = np.random.default_rng(11)
    x = rng.normal(0, 0.03, 250 * 300)
    snr = snr_metrics(x, x, 250.0, 8.0)["raw"]["snr_db"]
    assert snr is None or snr < -15


def test_gp_reports_leave_one_out_skill_and_bounds():
    obs = [{"composition_wt_pct": c, "value": v} for c, v in ((0, 0.2), (10, 0.66), (20, 0.15), (30, 0.36))]
    r = run_optimization(obs)
    assert r["leave_one_out"]["n"] == 4
    assert isinstance(r["hyperparameters_at_bounds"], list)


def test_duplicate_capture_is_detected_and_not_concatenated(tmp_path):
    from app.signal_processing.io import build_signal, inspect_table, read_table
    rng = np.random.default_rng(12)
    v = rng.normal(0, 0.1, 1000)
    lines = ["Model,MSO24", "Sample Interval,0.004", "TIME,CH1"]
    for _ in range(2):   # the same capture written twice
        lines += [f"{i * 0.004:.3f},{x:.6f}" for i, x in enumerate(v)]
    p = tmp_path / "dup.csv"
    p.write_text("\n".join(lines))
    tbl = read_table(p, "csv")
    insp = inspect_table(tbl)
    assert insp["segments"][1]["duplicate_of"] == 0
    assert any("exact copy" in w for w in insp["warnings"])
    mapping = {"time_column": "TIME", "value_column": "CH1", "sampling_interval_s": 0.004}
    sig = build_signal(tbl, insp, mapping, {"segment_mode": "concatenate"})
    assert len(sig.v) == 1000


def test_adc_quantisation_is_reported():
    from app.signal_processing.taps import adc_step
    rng = np.random.default_rng(13)
    raw = np.round(rng.normal(0, 0.015, 5000) / 0.02) * 0.02     # 20 mV steps, noise below one step
    assert abs(adc_step(raw) - 0.02) < 1e-9
    g = generate(dict(n_taps=600, sampling_interval_s=0.004, pulse_amplitude_v=0.12, noise_std_v=0.01, interference_amp_v=0.0,
                      anomaly_probability=0.0, drift_pct=0.0, seed=14))
    q = np.round(g["v"] / 0.02) * 0.02
    y, det, rows = _taps(q, 250.0, BASE)
    d = amplitude_diagnostics(y, 250.0, rows, det, raw=q)
    assert abs(d["adc_step_v"] - 0.02) < 1e-9
    assert any("vertical resolution" in w for w in d.get("warnings", []))


def test_sampling_phase_share_is_measured_and_removed():
    # constant true amplitude, narrow pulses at 4 ms: all tap-to-tap variation comes from sampling phase
    g = generate(dict(n_taps=1500, sampling_interval_s=0.004, pulse_amplitude_v=0.5, noise_std_v=0.005, interference_amp_v=0.0,
                      tap_rate_hz=8.009, anomaly_probability=0.0, drift_pct=0.0, gain_variation_pct=0.0, timing_jitter_ms=0.3,
                      pulse_width_ms=5.0, seed=11))
    y, det, rows = _taps(g["v"], 250.0, BASE, rate=8.009)
    d = amplitude_diagnostics(y, 250.0, rows, det)
    assert d["sampling_phase_r2"] > 0.5
    assert d["tap_to_tap_cv_phase_corrected_pct"] < 0.7 * d["tap_to_tap_cv_pct"]


def test_effective_sample_size_never_exceeds_tap_count():
    from app.drift.analysis import fit_drift_models
    rng = np.random.default_rng(15)
    t = np.arange(2000) / 8.0
    v = 0.5 + 0.02 * np.where(np.arange(2000) % 2, 1, -1) + rng.normal(0, 0.005, 2000)   # alternating: negative autocorrelation
    fit = fit_drift_models(t, v, n_boot=0)
    assert fit["effective_sample_size"] <= 2000
