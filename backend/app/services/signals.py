"""Loading dataset signals with caching. Raw files are parsed once and cached as NumPy arrays."""
from __future__ import annotations

import json
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.models import Dataset
from app.signal_processing.io import RawTable, Signal, build_signal, read_table

_lock = threading.Lock()
_signal_cache: OrderedDict[str, Signal] = OrderedDict()
_MAX = 12

DEFAULT_ANALYSIS_CONFIG = {"segment_mode": "first", "segment_index": 0, "window_start_s": None, "window_end_s": None}


def load_table(ds: Dataset) -> RawTable:
    cache = get_settings().cache_dir / f"{ds.id}_{ds.sha256[:12]}.npz"
    if cache.exists():
        z = np.load(cache, allow_pickle=False)
        meta = json.loads(str(z["__meta__"]))
        frame = pd.DataFrame({c: z[f"c{i}"] for i, c in enumerate(meta["columns"])})
        return RawTable(frame=frame, column_names=meta["columns"], header_row=meta["header_row"],
                        data_start_row=meta["data_start_row"], metadata=meta["metadata"], delimiter=meta["delimiter"])
    tbl = read_table(Path(ds.stored_path), ds.file_format)
    meta = {"columns": [str(c) for c in tbl.column_names], "header_row": tbl.header_row, "data_start_row": tbl.data_start_row,
            "metadata": tbl.metadata, "delimiter": tbl.delimiter}
    arrays = {f"c{i}": tbl.frame[c].to_numpy(float) for i, c in enumerate(tbl.column_names)}
    np.savez(cache, __meta__=np.array(json.dumps(meta)), **arrays)
    tbl.frame.columns = meta["columns"]
    tbl.column_names = meta["columns"]
    return tbl


def get_signal(ds: Dataset) -> Signal:
    if ds.column_mapping is None or ds.inspection is None:
        raise ValueError("Dataset has no confirmed column mapping.")
    cfg = {**DEFAULT_ANALYSIS_CONFIG, **(ds.analysis_config or {})}
    key = f"{ds.id}|{json.dumps(ds.column_mapping, sort_keys=True)}|{json.dumps(cfg, sort_keys=True)}"
    with _lock:
        if key in _signal_cache:
            _signal_cache.move_to_end(key)
            return _signal_cache[key]
    sig = build_signal(load_table(ds), ds.inspection, ds.column_mapping, cfg)
    with _lock:
        _signal_cache[key] = sig
        while len(_signal_cache) > _MAX:
            _signal_cache.popitem(last=False)
    return sig


def invalidate(dataset_id: str) -> None:
    with _lock:
        for k in [k for k in _signal_cache if k.startswith(dataset_id + "|")]:
            _signal_cache.pop(k, None)
    for f in get_settings().cache_dir.glob(f"{dataset_id}_*.npz"):
        f.unlink(missing_ok=True)
