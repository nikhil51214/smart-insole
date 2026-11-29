"""Robust loading and inspection of sensor recordings (CSV, TXT, XLSX).

No assumption is made about column names or file layout. Instrument headers (for
example Tektronix oscilloscope exports with key,value metadata rows) are detected,
the numeric block is located automatically, and time/value columns are inferred with
a confidence score. When confidence is low the dataset is marked as needing a manual
column mapping.
"""
from __future__ import annotations

import csv
import io
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

SUPPORTED_EXTENSIONS = {".csv": "csv", ".txt": "txt", ".tsv": "txt", ".dat": "txt", ".xlsx": "xlsx"}
TIME_NAME_RE = re.compile(r"^(t|time|times|sec|secs|seconds|s|timestamp|time\s*\(s\)|time_s|time \[s\])$", re.I)
VALUE_NAME_RE = re.compile(r"(ch\d*|volt|voltage|signal|sensor|amp|amplitude|output|v$|v\b|mv)", re.I)
FORCE_NAME_RE = re.compile(r"(force|load|newton|\bn\b|reference)", re.I)


class ParseError(ValueError):
    pass


def detect_format(filename: str, head: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ParseError(f"Unsupported file type '{ext}'. Supported: CSV, TXT/TSV/DAT, XLSX.")
    fmt = SUPPORTED_EXTENSIONS[ext]
    if fmt == "xlsx" and not head.startswith(b"PK"):
        raise ParseError("File has .xlsx extension but is not a valid Excel workbook.")
    if fmt != "xlsx":
        if b"\x00" in head[:4096]:
            raise ParseError("File appears to be binary, not delimited text.")
    return fmt


def _is_num(tok: str) -> bool:
    tok = tok.strip()
    if tok == "":
        return False
    try:
        float(tok)
        return True
    except ValueError:
        return False


def _split(line: str, delim: str | None) -> list[str]:
    if delim is None:
        return line.split()
    return next(csv.reader([line], delimiter=delim)) if line else []


def _sniff_delimiter(lines: list[str]) -> str | None:
    best, best_score = None, -1.0
    for d in [",", "\t", ";", None]:
        counts, numeric_rows = [], 0
        for ln in lines:
            parts = _split(ln, d)
            counts.append(len(parts))
            if sum(_is_num(p) for p in parts) >= 2:
                numeric_rows += 1
        if not counts:
            continue
        mode = max(set(counts), key=counts.count)
        consistency = counts.count(mode) / len(counts)
        score = numeric_rows / len(lines) * consistency * (1 if mode >= 2 else 0)
        if score > best_score:
            best, best_score = d, score
    return best


@dataclass
class RawTable:
    frame: pd.DataFrame                    # numeric block, columns as found
    column_names: list[str]
    header_row: int | None                 # row index (0-based) of column header line, if any
    data_start_row: int
    metadata: dict[str, str] = field(default_factory=dict)
    delimiter: str | None = ","


def _locate_numeric_block(rows: list[list[str]]) -> int:
    """Index of the first row from which ≥90% of the next 30 rows have ≥2 numeric fields."""
    flags = [sum(_is_num(p) for p in r) >= 2 for r in rows]
    n = len(rows)
    for i in range(n):
        if not flags[i]:
            continue
        win = flags[i : min(n, i + 30)]
        if sum(win) / len(win) >= 0.9:
            return i
    raise ParseError("Could not find a block of numeric data (need at least two numeric columns).")


MAX_XLSX_UNCOMPRESSED = 300 * 1024 * 1024
MAX_XLSX_RATIO = 100  # real workbooks compress roughly 5 to 20 times; far higher ratios indicate a decompression bomb


def _check_xlsx_expansion(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            expanded = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile as exc:
        raise ParseError(f"Could not read Excel file: {exc}") from exc
    size = max(1, path.stat().st_size)
    if expanded > MAX_XLSX_UNCOMPRESSED or expanded / size > MAX_XLSX_RATIO:
        raise ParseError(f"This workbook expands to {expanded / 2**20:.0f} MB from {size / 2**20:.2f} MB, which is beyond "
                         f"what this tool reads safely ({MAX_XLSX_UNCOMPRESSED // 2**20} MB, {MAX_XLSX_RATIO}:1). "
                         "Export the sheet as CSV instead.")


def read_table(path: Path, fmt: str) -> RawTable:
    if fmt == "xlsx":
        _check_xlsx_expansion(path)
        try:
            raw = pd.read_excel(path, header=None, sheet_name=0, engine="openpyxl")
        except Exception as exc:  # noqa: BLE001
            raise ParseError(f"Could not read Excel file: {exc}") from exc
        rows = [["" if (isinstance(x, float) and math.isnan(x)) else str(x) for x in r] for r in raw.itertuples(index=False)]
        delim = None
    else:
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
        lines = text.splitlines()
        if len(lines) < 3:
            raise ParseError("File has fewer than 3 lines.")
        probe = [ln for ln in lines[: min(len(lines), 400)] if ln.strip()]
        delim = _sniff_delimiter(probe[-200:])
        rows = [_split(ln, delim) for ln in lines]
    start = _locate_numeric_block(rows[: min(len(rows), 5000)])
    width = max(len(r) for r in rows[start : start + 50])
    header_row, names = None, [f"col{j}" for j in range(width)]
    if start > 0:
        cand = rows[start - 1]
        if cand and sum(_is_num(p) for p in cand) == 0 and len([c for c in cand if c.strip()]) >= 2:
            header_row = start - 1
            names = [(cand[j].strip() if j < len(cand) and cand[j].strip() else f"col{j}") for j in range(width)]
    metadata = {}
    for r in rows[: header_row if header_row is not None else start]:
        if len(r) >= 2 and r[0].strip() and r[1].strip():
            metadata[r[0].strip()] = r[1].strip()
    if fmt == "xlsx":
        body = pd.DataFrame([r[:width] + [""] * (width - len(r)) for r in rows[start:]], columns=names)
        frame = body.apply(pd.to_numeric, errors="coerce")
    else:
        sep = r"\s+" if delim is None else delim
        frame = pd.read_csv(io.StringIO("\n".join(lines[start:])), sep=sep, header=None, names=names,
                            engine="python" if delim is None else "c", on_bad_lines="skip")
        frame = frame.apply(pd.to_numeric, errors="coerce")
    frame = frame.dropna(axis=1, how="all")
    if frame.shape[1] < 2:
        raise ParseError("Need at least two numeric columns (time and sensor value).")
    return RawTable(frame=frame.reset_index(drop=True), column_names=list(frame.columns), header_row=header_row,
                    data_start_row=start, metadata=metadata, delimiter=delim)


def _meta_float(meta: dict[str, str], *keys: str) -> float | None:
    for k, v in meta.items():
        if any(k.lower().replace("_", " ") == key for key in keys):
            try:
                return float(v)
            except ValueError:
                return None
    return None


def guess_columns(frame: pd.DataFrame) -> dict:
    cols = list(frame.columns)
    info = []
    for c in cols:
        s = frame[c]
        finite = s[np.isfinite(s)]
        d = np.diff(finite.to_numpy()) if len(finite) > 1 else np.array([0.0])
        info.append({
            "name": str(c),
            "numeric_fraction": float(len(finite) / max(1, len(s))),
            "nondecreasing_fraction": float(np.mean(d >= 0)) if len(d) else 0.0,
            "std": float(finite.std()) if len(finite) > 1 else 0.0,
            "name_suggests": "time" if TIME_NAME_RE.match(str(c).strip()) else
                             "force" if FORCE_NAME_RE.search(str(c)) else
                             "value" if VALUE_NAME_RE.search(str(c)) else None,
        })
    time_col, conf_t = None, 0.0
    by_name = [i for i in info if i["name_suggests"] == "time"]
    if by_name:
        time_col, conf_t = by_name[0]["name"], 0.95
    else:
        mono = sorted(info, key=lambda i: -i["nondecreasing_fraction"])
        if mono and mono[0]["nondecreasing_fraction"] > 0.98:
            time_col, conf_t = mono[0]["name"], 0.75
    rest = [i for i in info if i["name"] != time_col and i["numeric_fraction"] > 0.5]
    val_col, conf_v = None, 0.0
    by_val = [i for i in rest if i["name_suggests"] == "value"]
    if by_val:
        val_col, conf_v = by_val[0]["name"], 0.95
    elif len(rest) == 1:
        val_col, conf_v = rest[0]["name"], 0.8
    elif rest:
        val_col, conf_v = max(rest, key=lambda i: i["std"])["name"], 0.45
    force = [i["name"] for i in rest if i["name_suggests"] == "force" and i["name"] != val_col]
    confidence = min(conf_t, conf_v)
    return {"columns": info, "time_column": time_col, "value_column": val_col,
            "force_column": force[0] if force else None, "confidence": round(confidence, 2),
            "needs_mapping": confidence < 0.7 or time_col is None or val_col is None}


def segments_from_time(t: np.ndarray) -> list[tuple[int, int]]:
    """Split into contiguous captures wherever the time axis jumps backwards."""
    resets = np.where(np.diff(t) < 0)[0] + 1
    bounds = [0, *resets.tolist(), len(t)]
    return [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1) if bounds[i + 1] - bounds[i] > 1]


def inspect_table(tbl: RawTable, time_col: str | None = None, value_col: str | None = None,
                  force_col: str | None = None, user_dt: float | None = None) -> dict:
    guess = guess_columns(tbl.frame)
    time_col = time_col or guess["time_column"]
    value_col = value_col or guess["value_column"]
    force_col = force_col if force_col is not None else guess["force_column"]
    out: dict = {"metadata": tbl.metadata, "header_row": tbl.header_row, "data_start_row": tbl.data_start_row,
                 "n_rows": int(len(tbl.frame)), "column_guess": guess, "time_column": time_col,
                 "value_column": value_col, "force_column": force_col, "warnings": [], "checks": {}}
    if time_col is None or value_col is None or time_col not in tbl.frame or value_col not in tbl.frame:
        out["needs_mapping"] = True
        out["warnings"].append("Time and/or value column could not be identified automatically. Please map columns.")
        return out
    out["needs_mapping"] = bool(guess["needs_mapping"]) and not (time_col and value_col)
    t = tbl.frame[time_col].to_numpy(float)
    v = tbl.frame[value_col].to_numpy(float)
    missing_t, missing_v = int(np.sum(~np.isfinite(t))), int(np.sum(~np.isfinite(v)))
    ok = np.isfinite(t) & np.isfinite(v)
    t, v = t[ok], v[ok]
    checks = out["checks"]
    checks["missing_time_values"] = missing_t
    checks["missing_or_invalid_values"] = missing_v
    checks["rows_dropped"] = int((~ok).sum())
    segs = segments_from_time(t)
    header_dt = _meta_float(tbl.metadata, "sample interval", "sampling interval", "dt", "xincr")
    dts = []
    seg_info = []
    total_dup = 0
    for k, (a, b) in enumerate(segs):
        ts = t[a:b]
        d = np.diff(ts)
        dup = int(np.sum(d == 0))
        total_dup += dup
        pos = d[d > 0]
        med = float(np.median(pos)) if len(pos) else float("nan")
        span_dt = float((ts[-1] - ts[0]) / (len(ts) - 1)) if len(ts) > 1 else float("nan")
        cv = float(np.std(pos) / np.mean(pos)) if len(pos) > 2 else 0.0
        dts.append(span_dt)
        seg_info.append({"index": k, "start_row": int(a), "end_row": int(b), "n_samples": int(b - a),
                         "t_start": float(ts[0]), "t_end": float(ts[-1]), "dt_from_span": span_dt,
                         "median_positive_step": med, "duplicate_timestamps": dup, "step_cv": round(cv, 4)})
    dt = user_dt or header_dt or (float(np.median(dts)) if dts else None)
    for s in seg_info:
        s["dt_used"] = dt
        s["duration_s"] = float(s["n_samples"] * dt) if dt else None
    # exact duplicate captures (e.g. the same acquisition exported twice) must not be analysed as independent data
    hashes = {}
    for k, (a, b) in enumerate(segs):
        key = (b - a, hash(np.round(v[a:b], 12).tobytes()))
        seg_info[k]["duplicate_of"] = hashes.get(key)
        hashes.setdefault(key, k)
    out["segments"] = seg_info
    out["sampling_interval_s"] = dt
    out["sampling_interval_source"] = "user" if user_dt else ("file header" if header_dt else "time column")
    out["sampling_frequency_hz"] = (1.0 / dt) if dt else None
    checks["n_segments"] = len(seg_info)
    checks["duplicate_timestamps"] = total_dup
    checks["duplicate_fraction"] = round(total_dup / max(1, len(t)), 4)
    irregular = any(s["step_cv"] > 0.05 for s in seg_info) and total_dup / max(1, len(t)) < 0.01
    checks["irregular_sampling"] = bool(irregular)
    precision_limited = total_dup / max(1, len(t)) > 0.01
    checks["time_precision_limited"] = bool(precision_limited)
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med))) * 1.4826 or float(np.std(v)) or 1e-12
    z = np.abs(v - med) / mad
    out_idx = np.where(z > 10)[0]
    top = out_idx[np.argsort(-z[out_idx])][:15]
    checks["potential_outliers"] = int(len(out_idx))
    out["outliers"] = [{"row": int(i), "time": float(t[i]), "value": float(v[i]), "robust_z": round(float(z[i]), 1)} for i in top]
    out["value_stats"] = {"min": float(v.min()), "max": float(v.max()), "mean": float(v.mean()), "median": med,
                          "std": float(v.std()), "robust_std": mad}
    if force_col and force_col in tbl.frame:
        out["has_force_reference"] = True
    else:
        out["has_force_reference"] = False
    w = out["warnings"]
    if len(seg_info) > 1:
        w.append(f"The time axis resets {len(seg_info) - 1} time(s): the file contains {len(seg_info)} separate captures. "
                 "Analyse a single capture, or concatenate captures explicitly (joins are marked).")
    dups = [s_ for s_ in seg_info if s_.get("duplicate_of") is not None]
    if dups:
        w.append("Capture " + ", ".join(f"{s_['index']} is an exact copy of capture {s_['duplicate_of']}" for s_ in dups)
                 + ". Duplicates are skipped when captures are concatenated; analysing both would count the same data twice.")
    if precision_limited:
        w.append(f"{total_dup} duplicate timestamps ({checks['duplicate_fraction']:.1%}): the time column has limited numeric precision. "
                 "A uniform time axis is reconstructed from the sampling interval.")
    if irregular:
        w.append("Sampling steps vary by more than 5%; the signal will be resampled onto a uniform grid for analysis.")
    if missing_v or missing_t:
        w.append(f"{missing_t + missing_v} missing or invalid values were removed.")
    if len(out_idx):
        w.append(f"{len(out_idx)} samples lie more than 10 robust standard deviations from the median (possible spikes).")
    if dt is None:
        w.append("Sampling interval could not be determined. Please enter it manually.")
        out["needs_mapping"] = True
    if not out["has_force_reference"]:
        w.append("No applied-force reference column: sensitivity drift cannot be separated from changes in applied force.")
    return out


@dataclass
class Signal:
    t: np.ndarray
    v: np.ndarray
    dt: float
    force: np.ndarray | None
    joins_s: list[float]
    provenance: list[str]
    segment_indices: list[int]

    @property
    def fs(self) -> float:
        return 1.0 / self.dt

    @property
    def duration_s(self) -> float:
        return len(self.v) * self.dt


def build_signal(tbl: RawTable, inspection: dict, mapping: dict, config: dict) -> Signal:
    """Assemble the analysis signal according to the dataset mapping and analysis configuration."""
    tcol, vcol = mapping["time_column"], mapping["value_column"]
    fcol = mapping.get("force_column")
    t = tbl.frame[tcol].to_numpy(float)
    v = tbl.frame[vcol].to_numpy(float)
    f = tbl.frame[fcol].to_numpy(float) if fcol and fcol in tbl.frame else None
    ok = np.isfinite(t) & np.isfinite(v)
    t, v = t[ok], v[ok]
    if f is not None:
        f = f[ok]
    dt = mapping.get("sampling_interval_s") or inspection.get("sampling_interval_s")
    if not dt:
        raise ParseError("Sampling interval unknown; set it in the column mapping.")
    segs = segments_from_time(t)
    mode = config.get("segment_mode", "first")
    if mode == "concatenate":
        seen, chosen = set(), []
        for k, (a, b) in enumerate(segs):
            key = (b - a, hash(np.round(v[a:b], 12).tobytes()))
            if key not in seen:
                seen.add(key)
                chosen.append(k)
    elif mode == "single":
        idx = int(config.get("segment_index", 0))
        if idx >= len(segs):
            raise ParseError(f"Segment {idx} does not exist (file has {len(segs)}).")
        chosen = [idx]
    else:
        chosen = [0]
    vs, fs_, joins, prov = [], [], [], []
    offset = 0.0
    for k in chosen:
        a, b = segs[k]
        seg_t, seg_v = t[a:b], v[a:b]
        d = np.diff(seg_t)
        pos = d[d > 0]
        irregular = len(pos) > 2 and np.std(pos) / np.mean(pos) > 0.05 and np.mean(d == 0) < 0.01
        if irregular:
            grid = np.arange(seg_t[0], seg_t[-1], dt)
            seg_v = np.interp(grid, seg_t, seg_v)
            prov.append(f"capture {k}: irregular sampling, linearly resampled to {dt*1e3:g} ms")
        vs.append(seg_v)
        if f is not None:
            fs_.append(np.interp(np.linspace(0, 1, len(seg_v)), np.linspace(0, 1, b - a), f[a:b]))
        if offset > 0:
            joins.append(offset)
        offset += len(seg_v) * dt
    vv = np.concatenate(vs)
    tt = np.arange(len(vv)) * dt
    prov.append(f"uniform time axis reconstructed from sampling interval {dt*1e3:g} ms")
    if len(chosen) > 1:
        prov.append(f"{len(chosen)} captures concatenated; joins at " + ", ".join(f"{j:.1f} s" for j in joins))
    ff = np.concatenate(fs_) if fs_ else None
    t0 = config.get("window_start_s")
    t1 = config.get("window_end_s")
    if t0 is not None or t1 is not None:
        lo = int(max(0, (t0 or 0) / dt))
        hi = int(min(len(vv), (t1 / dt) if t1 else len(vv)))
        if hi - lo < 10:
            raise ParseError("Analysis window is empty.")
        vv, tt = vv[lo:hi], tt[lo:hi] - tt[lo]
        ff = ff[lo:hi] if ff is not None else None
        joins = [j - lo * dt for j in joins if lo * dt < j < hi * dt]
        prov.append(f"analysis window {lo*dt:g}–{hi*dt:g} s")
    return Signal(t=tt, v=vv, dt=float(dt), force=ff, joins_s=joins, provenance=prov, segment_indices=chosen)


def decimate_minmax(t: np.ndarray, y: np.ndarray, max_points: int) -> tuple[np.ndarray, np.ndarray]:
    """Envelope-preserving decimation for plotting: keeps min and max of each bucket."""
    n = len(y)
    if n <= max_points:
        return t, y
    buckets = max_points // 2
    edges = np.linspace(0, n, buckets + 1).astype(int)
    ti, yi = [], []
    for a, b in zip(edges[:-1], edges[1:]):
        if b <= a:
            continue
        seg = y[a:b]
        i_min, i_max = a + int(np.argmin(seg)), a + int(np.argmax(seg))
        for i in sorted((i_min, i_max)):
            ti.append(t[i]); yi.append(y[i])
    return np.asarray(ti), np.asarray(yi)
