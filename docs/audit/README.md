# Audit scripts

Reproduction scripts for `docs/ML_VALIDATION_REPORT.md`. Each script prints the evidence for one or more findings.
They import the backend directly and read the stored recordings, so run them with the backend's virtual environment
and a database that has been seeded (`python scripts/seed_experiments.py`):

```bash
cd docs/audit
../../backend/.venv/bin/python a1_noise_floor.py
```

`common.py` sets the backend path (edit it if your checkout lives elsewhere). `before.json` and `after.json` are the
stored results captured before and after the fixes.

| Script | Findings |
| --- | --- |
| a1_noise_floor.py | S2, S3 (null test, amplitude recovery) |
| a2_sampling.py | D3, S1, S4, detection at realistic SNR |
| a3_notch.py, a3b_mains.py, a3c_mains_sub.py | S1 (notch trade-off, mains wander, subtraction) |
| a4_anomaly_drift.py | A1, A2, C4 |
| a5_acf.py, a6_phase.py | S4 |
| a7_comp_gp.py | C1, C2, C3, G1 |
| a8_bsa.py, a9.py, a10_floor_corr.py | S3 (rejected corrections) |
| a11_after.py | results after the fixes |
| a12_io.py, a13_dup.py, a14_quant.py | time axis check, D1, D2 |
