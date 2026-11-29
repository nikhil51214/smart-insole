import numpy as np
import pandas as pd
import pytest

from app.signal_processing.io import ParseError, build_signal, decimate_minmax, detect_format, inspect_table, read_table


def test_tektronix_layout_detected(tek_file):
    tbl = read_table(tek_file, "csv")
    assert tbl.metadata["Model"] == "MSO24"
    assert tbl.column_names == ["TIME", "CH1"]
    ins = inspect_table(tbl)
    assert ins["time_column"] == "TIME" and ins["value_column"] == "CH1"
    assert ins["sampling_interval_s"] == pytest.approx(0.004)
    assert ins["sampling_interval_source"] == "file header"
    assert ins["checks"]["n_segments"] == 2
    assert ins["checks"]["time_precision_limited"] is True
    assert not ins["needs_mapping"]


def test_build_signal_modes(tek_file):
    tbl = read_table(tek_file, "csv")
    ins = inspect_table(tbl)
    m = {"time_column": "TIME", "value_column": "CH1", "sampling_interval_s": 0.004}
    first = build_signal(tbl, ins, m, {"segment_mode": "first"})
    both = build_signal(tbl, ins, m, {"segment_mode": "concatenate"})
    assert both.duration_s > first.duration_s
    assert len(both.joins_s) == 1 and both.joins_s[0] == pytest.approx(first.duration_s)
    win = build_signal(tbl, ins, m, {"segment_mode": "first", "window_start_s": 5, "window_end_s": 15})
    assert win.duration_s == pytest.approx(10, abs=0.01)
    assert np.allclose(np.diff(win.t), 0.004)


def test_generic_named_columns_and_tsv(tmp_path):
    t = np.arange(0, 5, 0.002)
    df = pd.DataFrame({"index": np.arange(len(t)), "time_s": t, "voltage": np.sin(2 * np.pi * 8 * t)})
    p = tmp_path / "x.tsv"
    df.to_csv(p, sep="\t", index=False)
    ins = inspect_table(read_table(p, "txt"))
    assert ins["time_column"] == "time_s" and ins["value_column"] == "voltage"
    assert ins["sampling_interval_s"] == pytest.approx(0.002)


def test_xlsx(tmp_path):
    t = np.arange(0, 2, 0.004)
    p = tmp_path / "x.xlsx"
    pd.DataFrame({"Time": t, "Sensor": np.cos(t)}).to_excel(p, index=False)
    assert detect_format("x.xlsx", p.read_bytes()[:10]) == "xlsx"
    ins = inspect_table(read_table(p, "xlsx"))
    assert ins["time_column"] == "Time" and ins["value_column"] == "Sensor"


def test_ambiguous_columns_need_mapping(tmp_path):
    rng = np.random.default_rng(0)
    p = tmp_path / "amb.csv"
    pd.DataFrame({"a": rng.normal(size=500), "b": rng.normal(size=500), "c": rng.normal(size=500)}).to_csv(p, index=False)
    ins = inspect_table(read_table(p, "csv"))
    assert ins["needs_mapping"] is True


def test_missing_values_and_outliers(tmp_path):
    t = np.arange(0, 4, 0.004)
    v = np.random.default_rng(1).normal(0, 0.01, len(t))
    v[100] = 5.0
    lines = ["time,ch1"] + [f"{a},{b}" for a, b in zip(t, v)]
    lines[50] = "0.196,"
    p = tmp_path / "m.csv"
    p.write_text("\n".join(lines))
    ins = inspect_table(read_table(p, "csv"))
    assert ins["checks"]["rows_dropped"] >= 1
    assert ins["checks"]["potential_outliers"] >= 1
    assert ins["outliers"][0]["value"] == pytest.approx(5.0)


@pytest.mark.parametrize("name,head", [("a.pdf", b"%PDF"), ("a.xlsx", b"not a zip"), ("a.csv", b"\x00\x01\x02")])
def test_invalid_files(name, head):
    with pytest.raises(ParseError):
        detect_format(name, head)


def test_no_numeric_block(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("hello,world\nfoo,bar\nbaz,qux\n")
    with pytest.raises(ParseError):
        read_table(p, "csv")


def test_decimate_preserves_extremes():
    t = np.arange(100000.0)
    y = np.zeros_like(t); y[51234] = 7.0; y[777] = -3.0
    td, yd = decimate_minmax(t, y, 1000)
    assert len(yd) <= 1000 and yd.max() == 7.0 and yd.min() == -3.0
