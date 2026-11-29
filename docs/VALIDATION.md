# Validation notes: what the platform establishes and what it does not

This document records what was verified while building the platform, the results obtained on the four supplied recordings, and the limits of those results. It is written so that a reader can decide how much weight each number deserves.

## 1. The supplied data

**Label correction (30 November 2026).** The 20 wt% and 30 wt% recordings were originally filed under each other's names. The two sample files have been swapped and every result in this document has been recomputed with the corrected labels.

| File | Composition | Sampling | Captures | Analysed |
|---|---|---|---|---|
| `0wt_pvdf.csv` | 0 wt% (pure PVDF) | 2 ms | 2 | both captures concatenated, first 500 s, join at 400 s marked |
| `10wt_batio3.csv` | 10 wt% (re-test) | 4 ms | 2 | first capture, first 500 s |
| `20wt_batio3.csv` | 20 wt% | 4 ms | 2 | first capture, first 500 s |
| `30wt_batio3.csv` | 30 wt% | 4 ms | 2 | first capture, first 500 s |

Every file is a Tektronix MSO24 export whose time column has limited precision (about 98% duplicate timestamps), so the platform rebuilds a uniform time axis from the header's sample interval. Each file holds two separate captures whose time axis resets; they are never silently joined. In `30wt_batio3.csv` the second capture is an exact copy of the first, which the platform now detects and never counts twice. The tapping rig runs at about 8.0 Hz, and each tap produces a press pulse and an opposite-polarity release pulse. Mains interference at 50 Hz and its harmonics is strong in the 0, 20 and 30 wt% recordings. No applied-force reference was recorded.

## 2. Algorithm validation against known ground truth

An independent audit of the whole pipeline (`docs/ML_VALIDATION_REPORT.md`) changed several results below; the figures here are the corrected ones.

Because the real recordings have no labels, the algorithms were checked on synthetic signals with known taps, drift and injected spikes (Synthetic Data Lab, `tests/test_ml.py` and `tests/test_audit.py`). On a parametric set (8 Hz, 4 ms sampling, noise 0.03 V, 50 Hz interference, −5% exponential drift):

| Check | Result |
|---|---|
| Tap detection precision / recall / F1 | 0.999 / 0.995 / 0.997 |
| Median tap timing error | about 1 ms (one quarter of a sample at 4 ms) |
| Injected spike recall | 7 of 7 (flag precision 0.40, limited by the contamination setting) |
| Drift estimate (true −5%) | −4.3% (95% CI −5.4 to −3.2) |
| Median amplitude bias | +1.7%, but per-tap correlation with the true amplitude only 0.19 |

These checks hold for strong signals of the assumed shape. At realistic weak amplitudes the per-tap peak-to-peak is biased upwards by a noise floor and relative drift is attenuated (a true −10% read as −1.1% to −8.3% depending on amplitude), so weak recordings are flagged in the app.

On the real recordings the detector finds 99.7% of the expected taps for 10 wt% in threshold mode, and 84%, 62% and 37% for 20, 30 and 0 wt% in periodic mode, whose acceptance threshold now admits only 1% of noise-only cycles.

## 3. Results on the measured recordings

| Metric | 0 wt% | 10 wt% | 20 wt% | 30 wt% |
|---|---|---|---|---|
| Detected taps | 1,465 | 3,993 | 3,357 | 2,466 |
| Median per-tap peak-to-peak (V) | 0.316 | 0.690 | 0.414 | 0.181 |
| Amplitude / noise-only peak-to-peak | 1.9 (noise-dominated) | 3.1 | 3.4 | 2.9 |
| Median noise RMS between taps (mV) | 35.4 | 54.2 | 30.2 | 15.2 |
| Oscilloscope ADC step (mV) | 40 | 20 | 40 | 20 |
| Change, first versus last 50 s | not measurable | −8.1% | +26.3% | +26.2% |
| Repeatability CV, phase-corrected (%) | not measurable | 8.7 | 29.0 | 19.6 |
| Stability label | not measurable | decreasing | increasing | conditioning |
| Weighted score (default weights) | not ranked | 0.80 | 0.26 | 0.37 |

For 10 wt% the 95% bootstrap confidence interval of the window change is −10.0% to −5.9%. The 30 wt% response is best described by an exponential approach to a plateau (time constant about 65 s), consistent with a break-in period; 20 wt% increases steadily with no plateau inside 500 s. All three drift magnitudes are probably underestimated, because the amplitudes are only about three times the noise floor and synthetic tests show that this attenuates relative changes.

For 0, 20 and 30 wt% the noise is below one ADC step, so the noise values reflect the oscilloscope's volts-per-division setting as much as the film, and the 0 wt% recording was sampled at 2 ms while the others used 4 ms. Amplitude and noise are therefore not like-for-like across films.

**A note on earlier figures.** The presentation prepared before this platform quoted 0.78 V and −5.4% for 10 wt%, from the largest excursion within short 0.25 s windows. The platform measures each tap cycle and takes the median, now 0.69 V and −8.1%.

## 4. Drift compensation

Every method is fitted or initialised on the first half of the recording and judged on the second half. The audit found that the causal methods (moving reference, Kalman, robust normalisation) remove any slow change by construction: in a synthetic test they erased a genuine 10% drop in applied force and still reported an improvement. They are therefore reported as "cannot be validated". Only the model-gain method, which extrapolates a drift curve fitted on the first half, can be validated, and only where the held-out half shows significant drift.

| Composition | Held-out drift significant | Model-gain verdict |
|---|---|---|
| 0 wt% | no | not testable (noise-dominated) |
| 10 wt% | no | not testable |
| 20 wt% | yes | validated: 72% (exponential) and 78% (linear) reduction of the held-out trend |
| 30 wt% | no | not testable |

**What this does not establish.** Even the 20 wt% result cannot separate sensor drift from a slow change in tapping force, because no force reference was recorded.

## 5. What cannot be concluded from these data

- **No optimal composition.** There is one recording per composition, so differences include film-to-film and session-to-session variation. The ranking describes these four recordings only.
- **No loading classifier.** With one recording per class, any classifier would learn to recognise recordings rather than compositions. None was trained.
- **No separation of sensitivity drift and force drift.** This requires an independent load cell or force sensor in the rig.
- **Pulse timing features are resolution-limited.** At 2 to 4 ms sampling the pulses span only about one to two samples at half height, so rise time and pulse width are bounded by the sampling interval. Sampling at 1 ms or faster would fix this.
- **Anomaly categories are hypotheses.** A flagged tap is statistically unusual; physical inspection is needed before attributing it to a crack, delamination or loose wire.
- **No gait capability.** The data are tapping recordings from a rig. Gait monitoring is a documented future extension with an ingestion schema and no trained model.
- **Optimisation suggestions are guides.** The Gaussian process has no leave-one-out skill on three usable points (its error equals that of predicting the mean), so its suggestion reflects model assumptions. With the corrected composition labels the three usable points fall steadily from 10 to 30 wt%, so for peak-to-peak voltage the model's predicted mean peaks near 3 wt% and expected improvement points to 0 wt%, the low edge of the range, whose own recording was excluded as noise-dominated; treat it as a candidate for the next film, not an optimum. The only literature point used is the location of the reported maximum in Kim et al., *Nanomaterials* 8 (2018) 777, doi:10.3390/nano8100777, who found the output maximised at 10 wt% among 0, 10, 20 and 30 wt%.

## 6. Data needed to unlock the remaining features

| Feature | Data required |
|---|---|
| Statistically valid composition comparison and optimisation | At least three films per composition, each recorded on more than one day, ideally with intermediate loadings (5, 15, 25 wt%) |
| Separation of sensitivity drift from force drift | A load cell or force sensor recorded on a second oscilloscope channel |
| Reliable rise-time, pulse-width and peak-amplitude features | Sampling at 1 ms or faster (1 kHz or more; 0.5 ms preferred), the same for every film |
| Noise and weak-amplitude comparisons | A vertical scale fine enough that each pulse spans at least 50 ADC steps, identical across films |
| Long-term wear and fatigue modelling | Recordings of hours or thousands of cycles per film, with periodic re-tests |
| Loading or condition classifier | Many independent recordings per class, split by film and by day for validation |
| Gait monitoring models | Multi-sensor walking data (heel, metatarsal, toe, both feet) with IMU, force-plate or video reference events, from several subjects |

## 7. Engineering verification performed

- 56 backend tests and 22 frontend tests pass; the frontend type-checks and builds for production.
- A clean-room run on an empty database applied the migrations, seeded all four recordings through the API with identical tap counts, and the data were intact after restarting the API.
- Every dashboard page was exercised in a headless browser with no console or page errors, including the synthetic generation and evaluation, compensation comparison and PDF report workflows.
- `docker compose config` validates the Compose file. The Docker daemon was not available in the build environment, so the images themselves were not built there; the container steps (migrations, standalone Next.js server, seed script) were each run outside Docker.
