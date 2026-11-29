# ML Validation Report: Smart Insole Analytics

29 November 2026. The editable version of this report is the Claude doc of the same name; this copy is kept with the code.

**Label correction (30 November 2026).** The 20 wt% and 30 wt% recordings were originally filed under each other's names. Every composition label in this report has been corrected. The measured values are unchanged, because each belongs to a recording rather than to a label.

## Summary

The pipeline detects taps reliably on strong signals, but several of the numbers it reported did not measure what they claimed. I reproduced 17 problems. 12 are fixed in code with regression tests, 3 are partly fixed and flagged in the app, and 2 cannot be fixed without new recordings.

The findings that change conclusions:

1. **Compensation was declared validated by construction.** The causal methods divide each tap by a median of the taps just before it. In a synthetic test they erased a genuine 10% drop in applied force and still reported "improves stability". No causal method can now be called validated.
2. **The 0 wt% amplitude is mostly noise.** Its median peak-to-peak is only 1.9 times the peak-to-peak of noise alone. Its earlier "stable, −0.2%" label moved to −15.8% when only the tap acceptance threshold changed, so it is now reported as not measurable and is not ranked.
3. **The recordings are too coarsely quantised for a noise comparison.** One oscilloscope step is 20 mV or 40 mV, and for three films the noise is below one step. The low-noise criterion largely reflects the volts-per-division setting, not the material.
4. **Tap-to-tap variability is mostly a sampling artefact.** For 10 wt%, 82% of the detrended tap-to-tap variation follows where the sampling instants fall on each one-to-two-sample pulse. After removing it, repeatability is 8.7%, not 18.5%.
5. **The Gaussian-process optimiser has no predictive skill.** Its hyperparameters sit at their bounds, and leave-one-out error equals that of predicting the mean.
6. **A drift model does generalise for 20 wt%.** Fitted on the first half only, exponential and linear gain curves removed 72% and 78% of the held-out drift trend. This is the one genuine out-of-sample result.

The ranking after the fixes is 10 wt% (score 0.80), 30 wt% (0.37), 20 wt% (0.26), with 0 wt% unranked. It still rests on one recording per composition and cannot establish an optimal loading.

## Scope and method

Every module that turns voltages into a reported number was read line by line: file parsing, filters, spectra and SNR, tap detection and features, anomaly detection, drift models, compensation, material scoring, Gaussian-process optimisation and the synthetic generator.

A suspected problem counted only if a script reproduced it, either on synthetic signals with known ground truth or on the four recordings. Nothing was changed without that evidence, and every fix was re-measured the same way. Two attempted corrections failed validation and were not adopted (section 2, findings S3 and S4).

| Check | Before | After |
| --- | --- | --- |
| Backend tests | 43 passing | 56 passing (13 new audit regression tests in `backend/tests/test_audit.py`) |
| Frontend tests | 22 passing | 22 passing, type-check and production build clean |
| Recordings re-analysed | | all four, plus both synthetic sets |

The audit scripts and the before and after result snapshots are in `docs/audit/`.

## 1. Data and acquisition

Two acquisition settings limit every amplitude-based result, and one file contains a duplicated capture.

| ID | Finding | Evidence | Status |
| --- | --- | --- | --- |
| D1 | The second capture in `30wt_batio3.csv` is an exact copy of the first. | 182,272 of 182,272 samples identical (other files: 7 to 16% coincidental matches, correlation near 0). Concatenating would count the same data twice and could put calibration data into the held-out half. | **Fixed.** Inspection flags exact duplicate captures; concatenation skips them. Published results used capture 0 only, so they were not affected. |
| D2 | Vertical resolution is too coarse. | One ADC step is 40 mV (0 and 20 wt%) or 20 mV (10 and 30 wt%). Median peak-to-peak spans 7.9, 34.5, 10.4 and 9.1 steps; noise RMS is 0.88, 2.71, 0.76 and 0.76 steps for 0, 10, 20 and 30 wt%. | **Cannot be fixed.** Reported per recording; the comparison warns that noise below about one step is mostly quantisation. |
| D3 | Sampling intervals differ (2 ms for 0 wt%, 4 ms for the others). | Keeping every second sample of the 0 wt% file lowered its median peak-to-peak from 197 to 162 mV (−18%) and its tap count from 2,031 to 1,505. | **Cannot be fixed.** The comparison states that amplitudes are not like-for-like. |

The uniform time axis rebuilt from the header interval is valid: in all eight captures the time span divided by the sample count matches the header interval to within 0.01%.

## 2. Signal processing and tap features

The per-tap peak-to-peak voltage, which drives most downstream results, carried four separate biases.

**S1. The mains notch distorted narrow pulses, by an amount that depended on the sampling interval.** On synthetic 3 ms pulses a Q = 15 zero-phase notch lowered peak-to-peak by 12.7% at 2 ms sampling and 4.7% at 4 ms. A narrower notch is not an option because the mains frequency wanders from 49.92 to 50.32 Hz within recordings. *Fixed:* mains is now removed by least-squares subtraction at a tracked frequency. Pulse bias is −0.4% at 2 ms and +3.5% at 4 ms, and a 50 mV interference at 50.2 Hz is suppressed by more than 34 dB. On real data the 10 wt% median rose from 657 to 690 mV.

**S2. The weak-signal detector accepted noise as taps.** Periodic mode accepted a cycle when its maximum exceeded 3σ. On pure noise matched to 0 wt%, it accepted 183 of 2,000 cycles (9.2%). *Fixed:* the threshold now gives a 1% acceptance probability for a noise-only window (3.6σ for 62 samples), and pure noise yields 32 of 2,000 (1.6%). The trade-off is lower recall on weak pulses: at 0.10 V amplitude recall fell from 0.66 to 0.35, while precision at 0.05 V rose from 0.84 to 0.92.

**S3. Peak-to-peak includes a noise floor, which inflates weak amplitudes and shrinks drift.** The peak-to-peak of noise alone in one tap window is 164 mV for 0 wt% and 62 to 220 mV for the others. On synthetic data a true −10% drift was measured as −1.1%, −6.9% and −8.3% at amplitudes of 0.1, 0.2 and 0.5 V. *Partly fixed:* each recording now reports its amplitude-to-noise-floor ratio (1.9, 3.1, 3.4, 2.9 for 0, 10, 20, 30 wt%). Below 2 the recording is excluded from ranking and optimisation and its stability is "not measurable"; below 4 a warning says drift is a lower bound. Two corrections failed validation and were not adopted: subtracting the floor over-corrected (−13.3% for a true −10%), and block-synchronous averaging, unbiased on synthetic data, broke on real data because the rig's timing jumps (timing residual SD of 10 to 23 ms in some 50 s blocks).

**S4. Tap-to-tap variability is dominated by sampling phase.** Pulses are one to two samples wide, so each tap is caught at a different point of its peak. The detrended 10 wt% amplitudes have autocorrelation −0.83 at lag 2 and +0.77 at lag 4, a beat between the 31.2-sample tap period and the sample grid. The sub-sample peak position explains 82% of that variance for 10 wt% and 13 to 20% for the others. Synthetic pulses with no true variation showed a 20.5% CV, and measured amplitudes correlated only 0.19 with the true per-tap gain. *Fixed for repeatability:* the share explained by phase is removed, so 10 wt% repeatability is 8.7% rather than 18.5%. Three-point peak interpolation was tested and rejected because it raised the CV from 19.8% to 26.5%.

**S5. Spectral SNR counted noise inside the tap-harmonic bands as signal.** *Fixed:* the noise floor interpolated from neighbouring bins is subtracted, and pure noise now reads below −15 dB. Raw spectral SNR changed from 12.6 to 12.5, 2.4 to 2.1, 3.9 to 3.4 and −2.8 to −4.8 dB for 10, 20, 30 and 0 wt%.

## 3. Anomaly detection

The reported anomaly rate was a setting, not a measurement, and slow drift produced false anomalies.

**A1. The flagged fraction equals the contamination setting by construction.** Isolation Forest flagged exactly 1.0% of taps in every recording at 1% contamination and 5.0% at 5%, yet that fraction was shown on the overview and in the comparison as if it described the film. *Fixed:* it is labelled as set by the parameter, and the comparison uses a contamination-independent robust z-score rate (fixed threshold of 6): 7.7%, 4.0%, 2.9% and 4.5% for 0, 10, 20 and 30 wt%.

**A2. Drift and a change of capture created anomalies.** In the concatenated 0 wt% recording, 20 of 21 flags fell after the capture join at 400 s. *Partly fixed:* each feature is now judged against its 30 s local median. Flags after the join fell to 8 of 15, and the score-to-time correlation is near zero for 10, 20 and 30 wt% (−0.02, +0.08, +0.08) but still −0.33 for 0 wt%.

**No accuracy claim is possible.** There are no labelled faults in the real data. On synthetic data all 7 injected spikes were found, but flag precision was 0.40 to 0.47 because a 1% contamination flags about 15 taps for 7 spikes. Amplitude-type features are correlated and affected by sampling phase (S4), so "unusual pulse shape" flags remain hypotheses.

## 4. Drift and compensation

The most serious problem in the audit: the validation of compensation could not fail for three of the four methods.

**C1. Causal compensation was validated by construction.** Moving reference, Kalman and robust normalisation divide each tap by an estimate built from preceding taps, so any slow change disappears. In a synthetic recording with a constant sensor and a genuine 10% drop in applied force, all three reported "improves stability" with 82 to 93% "drift reduction", and the compensated output after the drop was 1.000 to 1.002 times the level before it: the real change was erased. *Fixed:* these methods now return "cannot be validated" and say why. Only the model-gain method, which fits a drift curve on the first half and extrapolates it, can pass.

**C2. Reductions were reported where there was no drift to reduce.** The 30 wt% result claimed a 74% reduction, but the uncompensated held-out slope had a 95% interval of −1.2 to +4.2 %/100 s. *Fixed:* a block-bootstrap interval is computed for the held-out slope, and when it includes zero the test is declared uninformative.

**C3. The Kalman filter leaked held-out data.** Its noise parameters were estimated on the whole series, including the held-out half; the fitted process variance differed 1.3 to 2.5 times from a calibration-only fit. *Fixed:* both are estimated on the calibration half.

**C4. Two intervals assumed independence.** The Theil-Sen interval treated autocorrelated time bins as independent, and the effective sample size could exceed the number of taps (7,110 of 3,122 for 30 wt%). *Fixed:* block-bootstrap interval; effective size capped. Re-running BIC model selection with the effective sample size changed no selected model.

**C5. A drift label was given to noise.** See S3: the 0 wt% "stable" label is now "not measurable".

What survives on the real recordings:

| Film | First vs last 50 s (95% CI) | Held-out drift significant | Model-gain on held-out data |
| --- | --- | --- | --- |
| 20 wt% | +26.3% (+14.9 to +34.7) | yes | **validated**: 72% (exponential), 78% (linear) reduction |
| 30 wt% | +26.2% (+18.9 to +35.5) | no | not testable |
| 10 wt% | −8.1% (−10.0 to −5.9) | no | not testable |
| 0 wt% | not measurable | no | not testable |

Even the 20 wt% result cannot separate sensor drift from a change in tapping force, because the rig records no force reference.

## 5. Comparison and optimisation

The optimiser had no demonstrated skill and the ranking mixed material properties with instrument settings.

**G1. The Gaussian process collapses to the mean.** With four points its signal variance, length scale and noise all sit at their bounds (noise 0.99 of a maximum of 1.0), so the fit is nearly flat. Leave-one-out error was 0.264 V against 0.264 V for predicting the mean of the other points, and the 95% interval covered 3 of 4 held-out points. With 0 wt% excluded it is 0.312 against 0.312 V and 1 of 3. *Fixed:* every run reports its leave-one-out skill and any hyperparameters at bounds, excludes noise-dominated recordings, and says the suggestion (now 9 wt%) reflects model assumptions rather than data.

**R1. The weighted ranking contained confounds.** *Partly fixed:*

- Drift is counted twice: "signal stability" and "low drift" both measure it, together 35% of the default weight. The page now says so.
- "Low noise" mostly reflects the oscilloscope setting (D2), and amplitude is not like-for-like across sampling intervals (D3). Both are now stated as warnings.
- Repeatability uses the phase-corrected CV (S4), and noise-dominated recordings are listed as not ranked.
- Min-max scaling over three or four items exaggerates small differences. I did not add a bootstrap of ranks: resampling taps within one recording would understate the uncertainty, since the dominant variation is between films, which these data cannot measure.

**Researcher degrees of freedom.** Several thresholds (tap acceptance, contamination, edge guard) were tuned in earlier sessions while looking at these same four recordings. The synthetic checks limit how much this matters, but only new recordings analysed with frozen settings can rule it out.

## 6. Results before and after the fixes

The 10 wt% film still leads, but 0 wt% drops out of the ranking and no compensation claim survives for 10 or 30 wt%. Values are before → after.

| Metric | 0 wt% | 10 wt% | 20 wt% | 30 wt% |
| --- | --- | --- | --- | --- |
| Detected taps | 2,031 → 1,465 | 3,993 → 3,993 | 3,691 → 3,357 | 3,122 → 2,466 |
| Median peak-to-peak (V) | 0.197 → 0.316 | 0.657 → 0.690 | 0.355 → 0.414 | 0.150 → 0.181 |
| Amplitude / noise floor | 1.9 (noise-dominated) | 3.1 | 3.4 | 2.9 |
| First vs last 50 s | −0.2% → not measurable | −8.3% → −8.1% | +24.6% → +26.3% | +21.3% → +26.2% |
| Stability label | stable → not measurable | decreasing | increasing | conditioning |
| Repeatability CV (%) | 58.7 → not measurable | 17.8 → 8.7 | 34.8 → 29.0 | 29.2 → 19.6 |
| Compensation verdict | not needed → not testable | validated → not testable | validated → model-gain validated | validated → not testable |
| Robust anomaly rate | (1.0% by setting) → 7.7% | (1.0%) → 4.0% | (1.0%) → 4.5% | (1.0%) → 2.9% |
| Score (rank) | 0.48 (2) → not ranked | 0.70 (1) → 0.80 (1) | 0.32 (4) → 0.26 (3) | 0.38 (3) → 0.37 (2) |

The higher amplitudes after the fixes come from two causes: mains subtraction no longer flattens the pulse peaks (S1), and the stricter acceptance rule keeps fewer weak cycles (S2), which raises the median of the kept taps. For 20 and 30 wt% the second effect is a selection bias, so these medians are upper estimates.

## 7. Open issues and the data that would resolve them

The remaining limits come from how the recordings were acquired, so the next measurement campaign matters more than further modelling.

| Open issue | What resolves it |
| --- | --- |
| Amplitudes of weak films sit near the noise floor and are biased by tap selection (S3) | Finer vertical scale so a pulse spans at least 50 ADC steps, or the scope's high-resolution mode; the same volts-per-division for every film |
| Peak amplitude and repeatability depend on sampling phase; rise time and width are unmeasurable (S4, D3) | Sampling at 1 ms or faster (0.5 ms preferred), identical for all films |
| Compensation cannot be validated and drift cannot be attributed to the sensor (C1) | A load cell or force sensor recorded on a second channel |
| No composition effect can be separated from film-to-film variation (R1, G1) | At least three films per composition, each recorded on two or more days, analysed with the settings frozen beforehand |
| Anomaly categories are unverified (A2) | Recordings with deliberately introduced faults (loose contact, delamination, cable movement) as labelled examples |
| Selection-free amplitude for weak films failed on real data (S3) | A trigger or encoder signal from the tapping rig on another channel, giving each tap's true time |

One capture per file would also remove the duplicated-capture risk found in D1.
