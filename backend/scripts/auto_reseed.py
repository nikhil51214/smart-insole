"""Auto-reseed sample experiments when the data directory is empty.

This script is called by docker-entrypoint.sh on every container start.
It checks whether any uploads are present on disk.  When the directory is
empty (e.g. after Render restarts wipe ephemeral storage) it:

  1. Deletes every experiment whose dataset file is missing on disk.
  2. Re-seeds all four reference recordings from /app/sample_data.

Usage (called internally by docker-entrypoint.sh):
    python scripts/auto_reseed.py [--api URL] [--data DIR] [--wait N]
"""
import argparse
import os
import sys
import time
from pathlib import Path

import httpx

RECORDINGS = [
    {
        "file": "0wt_pvdf.csv",
        "name": "Pure PVDF film",
        "composition_wt_pct": 0,
        "sensor_id": "PENG-00",
        "segment_mode": "concatenate",
        "window_end_s": 500,
        "notes": (
            "First capture is 400 s long; the first 100 s of the second capture are "
            "concatenated to reach 500 s. The join at 400 s is marked in all analyses."
        ),
    },
    {
        "file": "10wt_batio3.csv",
        "name": "PVDF + 10 wt% BaTiO3 (re-test)",
        "composition_wt_pct": 10,
        "sensor_id": "PENG-10b",
        "segment_mode": "first",
        "window_end_s": 500,
        "notes": "Re-recorded 10 wt% film (10_wt_1).",
    },
    {
        "file": "20wt_batio3.csv",
        "name": "PVDF + 20 wt% BaTiO3",
        "composition_wt_pct": 20,
        "sensor_id": "PENG-20",
        "segment_mode": "first",
        "window_end_s": 500,
        "notes": "",
    },
    {
        "file": "30wt_batio3.csv",
        "name": "PVDF + 30 wt% BaTiO3",
        "composition_wt_pct": 30,
        "sensor_id": "PENG-30",
        "segment_mode": "first",
        "window_end_s": 500,
        "notes": "",
    },
]

REFERENCE_POINT = {
    "composition_wt_pct": 10,
    "normalized_response": 1.0,
    "citation": (
        "Kim H.S. et al., Dominant Role of Young's Modulus for Electric Power Generation in "
        "PVDF-BaTiO3 Composite-Based Piezoelectric Nanogenerator, Nanomaterials 8 (2018) 777, "
        "doi:10.3390/nano8100777"
    ),
    "notes": (
        "Authors report piezoelectric outputs maximised at 10 wt% BTO among 0, 10, 20, 30 wt%. "
        "Only the location of the maximum is used; other compositions are not digitised."
    ),
}


def wait_for_api(client: httpx.Client, retries: int = 60, interval: float = 2.0) -> bool:
    """Block until /health responds 200 or timeout."""
    for i in range(retries):
        try:
            r = client.get("/health", timeout=5)
            if r.status_code == 200:
                print(f"[auto_reseed] API healthy after {i * interval:.0f}s")
                return True
        except Exception:
            pass
        time.sleep(interval)
    print("[auto_reseed] Timed out waiting for API — aborting reseed", flush=True)
    return False


def uploads_missing(data_dir: str) -> bool:
    """Return True when the uploads directory is absent or empty."""
    uploads = Path(data_dir) / "uploads"
    if not uploads.exists():
        return True
    files = list(uploads.rglob("*"))
    return len([f for f in files if f.is_file()]) == 0


def delete_broken_experiments(client: httpx.Client, data_dir: str) -> None:
    """Delete DB experiments whose stored file no longer exists on disk."""
    try:
        experiments = client.get("/experiments", timeout=30).json()
    except Exception as exc:
        print(f"[auto_reseed] Could not fetch experiments: {exc}", flush=True)
        return

    for exp in experiments:
        exp_id = exp["id"]
        try:
            datasets = client.get(f"/experiments/{exp_id}/datasets", timeout=30).json()
        except Exception:
            datasets = []
        for ds in datasets:
            stored = ds.get("stored_path") or ""
            if stored and not Path(stored).exists():
                print(f"[auto_reseed] File missing for dataset {ds['id']} ({stored}) — deleting experiment {exp_id}", flush=True)
                try:
                    client.delete(f"/experiments/{exp_id}", timeout=30)
                except Exception as exc:
                    print(f"[auto_reseed]   delete failed: {exc}", flush=True)
                break  # experiment deleted, skip remaining datasets


def seed(client: httpx.Client, data_dir: str) -> None:
    """Upload and analyse all sample recordings."""
    try:
        existing = {e["name"] for e in client.get("/experiments", timeout=30).json()}
    except Exception as exc:
        print(f"[auto_reseed] Could not fetch existing experiments: {exc}", flush=True)
        existing = set()

    for rec in RECORDINGS:
        if rec["name"] in existing:
            print(f"[auto_reseed] skip (exists): {rec['name']}", flush=True)
            continue
        try:
            exp = client.post(
                "/experiments",
                json={
                    "name": rec["name"],
                    "composition_wt_pct": rec["composition_wt_pct"],
                    "sensor_id": rec["sensor_id"],
                    "duration_s": rec["window_end_s"],
                    "material_notes": "PVDF/BaTiO3 composite film, piezoelectric nanogenerator",
                    "notes": rec["notes"] or None,
                },
                timeout=30,
            ).json()
        except Exception as exc:
            print(f"[auto_reseed] Failed to create experiment {rec['name']}: {exc}", flush=True)
            continue

        csv_path = Path(data_dir) / rec["file"]
        if not csv_path.exists():
            # Fall back to bundled sample_data inside the image
            csv_path = Path("/app/sample_data") / rec["file"]
        if not csv_path.exists():
            print(f"[auto_reseed] CSV not found for {rec['name']}, skipping upload", flush=True)
            continue

        try:
            with csv_path.open("rb") as fh:
                r = client.post(
                    f"/experiments/{exp['id']}/datasets",
                    files={"file": (rec["file"], fh, "text/csv")},
                    data={"segment_mode": rec["segment_mode"], "window_end_s": str(rec["window_end_s"])},
                    timeout=120,
                )
            r.raise_for_status()
            ds = r.json()
            print(f"[auto_reseed] uploaded {rec['file']}: status={ds['status']}", flush=True)
        except Exception as exc:
            print(f"[auto_reseed] Upload failed for {rec['name']}: {exc}", flush=True)
            continue

        try:
            job = client.post(f"/experiments/{exp['id']}/analyze", timeout=30).json()
            while job["status"] in ("queued", "running"):
                time.sleep(1)
                job = client.get(f"/jobs/{job['id']}", timeout=10).json()
            print(f"[auto_reseed] analysis {job['status']}: {job.get('result') or job.get('error')}", flush=True)
        except Exception as exc:
            print(f"[auto_reseed] Analysis failed for {rec['name']}: {exc}", flush=True)

    # Reference point
    try:
        refs = client.get("/reference-points", timeout=15).json()
        if not any("nano8100777" in r.get("citation", "") for r in refs):
            client.post("/reference-points", json=REFERENCE_POINT, timeout=15).raise_for_status()
            print("[auto_reseed] added reference point: Kim et al. 2018", flush=True)
    except Exception as exc:
        print(f"[auto_reseed] Reference point error: {exc}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/api")
    ap.add_argument("--data", default=os.environ.get("DATA_DIR", "/data"))
    ap.add_argument("--wait", type=int, default=20, help="Seconds to wait before first health check")
    args = ap.parse_args()

    if not uploads_missing(args.data):
        print("[auto_reseed] Uploads directory has files — skipping reseed.", flush=True)
        return 0

    print(f"[auto_reseed] Uploads directory is empty. Waiting {args.wait}s for API to start…", flush=True)
    time.sleep(args.wait)

    client = httpx.Client(base_url=args.api, timeout=30)
    if not wait_for_api(client):
        return 1

    print("[auto_reseed] Deleting experiments with missing files…", flush=True)
    delete_broken_experiments(client, args.data)

    print("[auto_reseed] Seeding sample data…", flush=True)
    seed(client, args.data)

    print("[auto_reseed] Done.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
