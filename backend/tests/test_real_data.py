"""Verification of the experimental observations against the actual recordings (skipped if sample data are absent).

These tests check hypotheses stated in the project brief against the measured files rather than hard-coding them.
"""
import numpy as np
import pytest

from app.drift.analysis import analyse_drift
from app.signal_processing.filters import DEFAULT_TAP_PIPELINE, apply_pipeline
from app.signal_processing.io import build_signal, inspect_table, read_table
from app.signal_processing.spectral import snr_metrics
from app.signal_processing.taps import detect_taps, detection_summary, extract_features
from tests.conftest import SAMPLE_DATA

FILES = {0: "0wt_pvdf.csv", 10: "10wt_batio3.csv", 20: "20wt_batio3.csv", 30: "30wt_batio3.csv"}
pytestmark = pytest.mark.skipif(not (SAMPLE_DATA / FILES[10]).exists(), reason="sample data not present")


@pytest.fixture(scope="module")
def analysed():
    out = {}
    for comp, name in FILES.items():
        tbl = read_table(SAMPLE_DATA / name, "csv")
        ins = inspect_table(tbl)
        m = {"time_column": ins["time_column"], "value_column": ins["value_column"], "sampling_interval_s": ins["sampling_interval_s"]}
        sig = build_signal(tbl, ins, m, {"segment_mode": "first", "window_end_s": 500})
        y, _ = apply_pipeline(sig.v, sig.fs, DEFAULT_TAP_PIPELINE)
        det = detect_taps(y, sig.fs)
        rows = extract_features(y, sig.fs, det)
        t = np.array([r["t_peak_s"] for r in rows]); v = np.array([r["peak_to_peak_v"] for r in rows])
        out[comp] = {"ins": ins, "sig": sig, "rows": rows, "summary": detection_summary(rows, det, sig.duration_s, sig.fs),
                     "snr": snr_metrics(sig.v, y, sig.fs, det.tap_rate_hz), "drift": analyse_drift(t, v, n_boot=40)}
    return out


def test_sampling_intervals_differ(analysed):
    assert analysed[0]["ins"]["sampling_interval_s"] == pytest.approx(0.002)
    for c in (10, 20, 30):
        assert analysed[c]["ins"]["sampling_interval_s"] == pytest.approx(0.004)


def test_every_file_has_two_captures(analysed):
    assert all(a["ins"]["checks"]["n_segments"] == 2 for a in analysed.values())


def test_tap_rate_is_8hz(analysed):
    for a in analysed.values():
        assert a["summary"]["tap_rate_hz_estimated"] == pytest.approx(8.0, abs=0.1)


def test_10wt_has_best_signal_to_interference(analysed):
    sir = {c: a["snr"]["raw"]["sir_db"] for c, a in analysed.items()}
    assert sir[10] == max(sir.values()) and sir[10] > 0
    assert sir[0] < 0 and sir[30] < 0  # 20 wt% sits near 0 dB (signal and mains comparable)


def test_20wt_extreme_spike_exists(analysed):
    # The single -2.94 V glitch is in the 20 wt% recording (composition labels corrected 30 Nov 2026).
    assert analysed[20]["sig"].v.min() < -2.5


def test_high_filler_conditioning_and_10wt_decline(analysed):
    d = {c: a["drift"]["window_change"]["pct"] for c, a in analysed.items()}
    assert d[20] > 15 and d[30] > 15
    assert -15 < d[10] < -3
    assert abs(d[0]) < 5
