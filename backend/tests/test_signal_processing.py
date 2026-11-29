import numpy as np
import pytest

from app.ml.synthetic import evaluate_detection, generate
from app.signal_processing.filters import FilterError, apply_pipeline, apply_step
from app.signal_processing.spectral import estimate_tap_rate, snr_metrics, welch_psd
from app.signal_processing.taps import detect_taps, detection_summary, extract_features

FS = 250.0


def _band_power(x, f0):
    f, p = welch_psd(x, FS, 8)
    return p[np.abs(f - f0) < 0.5].sum()


def test_notch_removes_mains():
    t = np.arange(0, 60, 1 / FS)
    x = 0.3 * np.sin(2 * np.pi * 50 * t) + 0.1 * np.sin(2 * np.pi * 8 * t)
    y, log = apply_pipeline(x, FS, [{"type": "notch", "freq_hz": 50, "q": 15, "harmonics": 3}])
    assert _band_power(y, 50) < _band_power(x, 50) * 1e-2
    assert _band_power(y, 8) == pytest.approx(_band_power(x, 8), rel=0.05)
    assert "notch" in log[0]


def test_filters_do_not_modify_input_and_validate():
    x = np.random.default_rng(0).normal(size=5000)
    x0 = x.copy()
    for step in ({"type": "lowpass", "cutoff_hz": 30}, {"type": "highpass", "cutoff_hz": 0.5}, {"type": "median", "window_ms": 12},
                 {"type": "moving_average", "window_ms": 20}, {"type": "baseline", "window_s": 1}, {"type": "normalize"}):
        y, _ = apply_step(x, FS, step)
        assert y.shape == x.shape and np.all(np.isfinite(y))
    assert np.array_equal(x, x0)
    with pytest.raises(FilterError):
        apply_step(x, FS, {"type": "lowpass", "cutoff_hz": 200})
    with pytest.raises(FilterError):
        apply_step(x, FS, {"type": "notch", "freq_hz": 200, "harmonics": 1})


def test_median_filter_removes_spike():
    x = np.zeros(1000); x[500] = 10
    y, _ = apply_step(x, FS, {"type": "median", "window_ms": 12})
    assert abs(y[500]) < 1e-9


def test_tap_rate_estimate():
    g = generate({"n_taps": 600, "tap_rate_hz": 7.3, "noise_std_v": 0.03, "seed": 3})
    y, _ = apply_pipeline(g["v"], FS, [{"type": "notch", "freq_hz": 50}])
    assert estimate_tap_rate(y, FS) == pytest.approx(7.3, rel=0.01)


@pytest.mark.parametrize("noise,mode", [(0.02, "threshold"), (0.08, "periodic")])
def test_tap_detection_against_ground_truth(noise, mode):
    g = generate({"n_taps": 800, "noise_std_v": noise, "anomaly_probability": 0, "seed": 1})
    y, _ = apply_pipeline(g["v"], FS, [{"type": "notch", "freq_hz": 50}, {"type": "baseline", "window_s": 1}])
    det = detect_taps(y, FS, {"mode": mode})
    rows = extract_features(y, FS, det)
    ev = evaluate_detection(g["truth"]["tap_times_s"], [r["t_peak_s"] for r in rows], 0.025)
    assert ev["precision"] > 0.97 and ev["recall"] > 0.95
    assert det.params["mode_used"] == mode


def test_features_are_physically_consistent():
    g = generate({"n_taps": 300, "noise_std_v": 0.02, "pulse_amplitude_v": 0.6, "drift_pct": 0, "gain_variation_pct": 0, "seed": 5})
    y, _ = apply_pipeline(g["v"], FS, [{"type": "notch", "freq_hz": 50}])
    det = detect_taps(y, FS)
    rows = extract_features(y, FS, det)
    for r in rows:
        assert r["positive_peak_v"] > 0 > r["negative_peak_v"]
        assert r["peak_to_peak_v"] == pytest.approx(r["positive_peak_v"] - r["negative_peak_v"])
        assert r["energy_v2s"] > 0 and r["area_vs"] > 0
        assert r["rise_time_ms"] is None or r["rise_time_ms"] >= 0
    vpp = np.median([r["peak_to_peak_v"] for r in rows])
    assert 0.6 < vpp < 1.1        # press 0.6 V plus release lobe
    # edge guard: no tap within 0.5 s of either end
    t = [r["t_peak_s"] for r in rows]
    assert min(t) >= 0.5 and max(t) <= len(y) / FS - 0.5
    sm = detection_summary(rows, det, len(y) / FS, FS)
    assert sm["detection_ratio"] > 0.95


def test_snr_definitions():
    g = generate({"n_taps": 800, "noise_std_v": 0.02, "interference_amp_v": 0.2, "seed": 2})
    y, _ = apply_pipeline(g["v"], FS, [{"type": "notch", "freq_hz": 50}])
    s = snr_metrics(g["v"], y, FS, 8.0)
    assert s["processed"]["sir_db"] > s["raw"]["sir_db"] + 20     # notch removes interference
    assert s["raw"]["snr_db"] is not None
