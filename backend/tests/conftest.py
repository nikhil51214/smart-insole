"""Test configuration: an isolated PostgreSQL database (migrated with Alembic) and a temporary data directory."""
import os
import tempfile
from pathlib import Path

import numpy as np
import pytest

_tmp = tempfile.mkdtemp(prefix="insole_test_")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://insole@localhost:5432/insole_test")
os.environ["DATA_DIR"] = _tmp

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database.session import get_engine  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
SAMPLE_DATA = BACKEND.parent / "sample_data"


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture()
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


def tektronix_csv(path: Path, dt=0.004, seconds=40.0, rate=8.0, amp=0.5, noise=0.02, two_captures=True, seed=0) -> Path:
    """A small file in the same layout as the experimental oscilloscope exports (metadata header, limited-precision time,
    two captures)."""
    from app.ml.synthetic import generate
    g = generate({"n_taps": int(seconds * rate), "tap_rate_hz": rate, "sampling_interval_s": dt, "pulse_amplitude_v": amp,
                  "noise_std_v": noise, "drift_pct": 0, "interference_amp_v": 0.02, "anomaly_probability": 0, "seed": seed})
    v = g["v"]
    lines = ["Model,MSO24", "Label,", "Waveform Type,ANALOG", "Horizontal Units,s", f"Sample Interval,{dt:.2E}",
             f"Record Length,{len(v)}", "Zero Index,0", "Vertical Units,V", ",", "Labels,", "TIME,CH1"]
    t = np.arange(len(v)) * dt - 5.0
    caps = [(t, v)] + ([(t[: len(v) // 2], v[: len(v) // 2] * 1.1)] if two_captures else [])
    for tt, vv in caps:
        lines += [f"{a:.2E},{b:.5f}" for a, b in zip(tt, vv)]
    path.write_text("\n".join(lines) + "\n")
    return path


@pytest.fixture()
def tek_file(tmp_path):
    return tektronix_csv(tmp_path / "scope.csv")
