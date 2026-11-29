import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "backend")))
os.chdir(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "backend")))
import numpy as np
from sqlalchemy import select
from app.database.session import SessionLocal
from app.models import Experiment, Dataset
from app.services.signals import get_signal
from app.services.pipeline import get_app_settings, feature_rows, latest_feature_set
from app.signal_processing.filters import apply_pipeline
from app.signal_processing.taps import detect_taps, extract_features, detection_summary

def load_real():
    db = SessionLocal()
    out = {}
    for e in db.scalars(select(Experiment)).all():
        if e.is_synthetic: continue
        ds = e.datasets[-1]
        sig = get_signal(ds)
        steps = get_app_settings(db)["preprocessing"]
        y, _ = apply_pipeline(sig.v, sig.fs, steps)
        fsr = latest_feature_set(db, ds.id)
        out[int(e.composition_wt_pct)] = dict(sig=sig, y=y, rows=feature_rows(fsr), fs_row=fsr, ds=ds)
    return db, out
