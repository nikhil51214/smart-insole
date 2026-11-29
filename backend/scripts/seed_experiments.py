"""Load the four experimental recordings through the public API and run the full analysis.

Usage:  python scripts/seed_experiments.py [--api http://localhost:8000/api] [--data ../sample_data]
"""
import argparse
import sys
import time
from pathlib import Path

import httpx

RECORDINGS = [
    {"file": "0wt_pvdf.csv", "name": "Pure PVDF film", "composition_wt_pct": 0, "sensor_id": "PENG-00",
     "segment_mode": "concatenate", "window_end_s": 500,
     "notes": "First capture is 400 s long; the first 100 s of the second capture are concatenated to reach 500 s. "
              "The join at 400 s is marked in all analyses."},
    {"file": "10wt_batio3.csv", "name": "PVDF + 10 wt% BaTiO3 (re-test)", "composition_wt_pct": 10, "sensor_id": "PENG-10b",
     "segment_mode": "first", "window_end_s": 500, "notes": "Re-recorded 10 wt% film (10_wt_1)."},
    {"file": "20wt_batio3.csv", "name": "PVDF + 20 wt% BaTiO3", "composition_wt_pct": 20, "sensor_id": "PENG-20",
     "segment_mode": "first", "window_end_s": 500, "notes": ""},
    {"file": "30wt_batio3.csv", "name": "PVDF + 30 wt% BaTiO3", "composition_wt_pct": 30, "sensor_id": "PENG-30",
     "segment_mode": "first", "window_end_s": 500, "notes": ""},
]


REFERENCE_POINT = {
    "composition_wt_pct": 10, "normalized_response": 1.0,
    "citation": "Kim H.S. et al., Dominant Role of Young's Modulus for Electric Power Generation in PVDF-BaTiO3 "
                "Composite-Based Piezoelectric Nanogenerator, Nanomaterials 8 (2018) 777, doi:10.3390/nano8100777",
    "notes": "Authors report piezoelectric outputs maximised at 10 wt% BTO among 0, 10, 20, 30 wt%. "
             "Only the location of the maximum is used; other compositions are not digitised.",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000/api")
    ap.add_argument("--data", default=str(Path(__file__).resolve().parents[2] / "sample_data"))
    args = ap.parse_args()
    c = httpx.Client(base_url=args.api, timeout=300)
    existing = {e["name"] for e in c.get("/experiments").json()}
    for rec in RECORDINGS:
        if rec["name"] in existing:
            print(f"skip (exists): {rec['name']}")
            continue
        exp = c.post("/experiments", json={"name": rec["name"], "composition_wt_pct": rec["composition_wt_pct"],
                                           "sensor_id": rec["sensor_id"], "duration_s": rec["window_end_s"],
                                           "material_notes": "PVDF/BaTiO3 composite film, piezoelectric nanogenerator",
                                           "notes": rec["notes"] or None}).json()
        path = Path(args.data) / rec["file"]
        with path.open("rb") as fh:
            r = c.post(f"/experiments/{exp['id']}/datasets", files={"file": (rec["file"], fh, "text/csv")},
                       data={"segment_mode": rec["segment_mode"], "window_end_s": str(rec["window_end_s"])})
        r.raise_for_status()
        ds = r.json()
        print(f"uploaded {rec['file']}: status={ds['status']}, warnings={len(ds['inspection'].get('warnings', []))}")
        job = c.post(f"/experiments/{exp['id']}/analyze").json()
        while job["status"] in ("queued", "running"):
            time.sleep(0.5)
            job = c.get(f"/jobs/{job['id']}").json()
        print(f"  analysis {job['status']}: {job.get('result') or job.get('error')}")
    # One verified literature point for the optimisation page (location of the reported maximum only).
    refs = c.get("/reference-points").json()
    if not any("nano8100777" in r["citation"] for r in refs):
        c.post("/reference-points", json=REFERENCE_POINT).raise_for_status()
        print("added reference point: Kim et al. 2018")
    return 0


if __name__ == "__main__":
    sys.exit(main())
