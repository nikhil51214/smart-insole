# Design review: Smart Insole Analytics

This note records the product design audit of the web application, what was found, and what was changed. Every screen still reads from and writes to the FastAPI backend; no view was replaced with placeholder or mock data.

## How the audit was run

Each of the 14 routes was loaded in a real Chrome instance at a desktop size (1440 px) and a phone size (390 px). For every page the audit script (`docs/audit/ui_audit.py`, run against a local `next start` on port 3000 with axe-core installed) took a full-page screenshot, ran axe-core 4.10 for accessibility violations, recorded console errors and failed network requests, checked for horizontal overflow, and clicked every visible button on a fresh page load to confirm that each one changed something on screen or made a request.

| Measure | Before | After |
| --- | --- | --- |
| axe-core violation nodes, all pages and sizes | 64 | 0 |
| of which serious or critical | 47 | 0 |
| Console or HTTP errors | 0 | 0 |
| Buttons with no visible effect | 0 (one false positive on reorder) | 0 |
| Frontend unit tests | 22 passing | 22 passing |
| Backend tests | 56 passing | 56 passing |

## Main findings

The application worked, but it looked and read like a generic dashboard template, and several screens made the reader translate engineering names into meaning.

1. **Identity.** A dark sidebar, rounded shadowed cards, an Inter typeface and uppercase badges gave no sense that this is an instrument for a materials lab.
2. **Hierarchy.** Every page opened with a large header, a picker and a row of four equal stat cards, so the most important fact about a recording (whether its signal is above the noise floor) had the same weight as its tap count.
3. **Language.** Column names such as `peak_to_peak_v`, `+peak`, `FWHM ms` and `pos_neg_ratio` appeared in tables, selects, chart axes and anomaly drivers. Meta lines were strings joined with middle dots.
4. **Warnings.** Measurement caveats appeared as up to four stacked alert boxes per page, so they were either ignored or crowded out the result.
5. **Accessibility.** Amber badges and unit labels failed contrast, card titles skipped from h1 to h3, several table headers were empty, a select had no label, and scrollable tables could not be reached by keyboard.
6. **Mobile.** Summary panels and key-value lists overflowed their cards, the drift method control wrapped badly, and the Plotly toolbar covered charts on touch screens.
7. **Honesty of display.** The experiment page showed the contamination-driven anomaly fraction rather than the robust rate, and the optimisation chart used two y-axes on one plot.

## What changed

**Visual system.** A bench-notebook palette (paper grey, white sheets, ink, graphite, hairline rules and a single cobalt accent), IBM Plex Sans throughout, panels with hairline borders and no shadows, and a light sidebar grouped by workflow: recordings, per-recording analysis, comparison across films, and lab and output. Synthetic data carries a hatched violet badge everywhere it appears, and noise-dominated recordings are hatched in charts.

**Recording bar.** Each per-recording page (signal, taps, anomalies, drift) now opens with one bar that holds the recording picker, a two-second trace drawn live from the signal API, the four readouts that decide how far the recording can be trusted (sampling interval, ADC step, tap count, signal to noise floor), and a single caveats line that expands into the full list with a link to the inspection report.

**Language.** A shared feature dictionary (`src/lib/features.ts`) gives every per-tap feature a plain name and unit, used in tables, selects, axes, anomaly drivers and the feature definitions. Meta strings are written as sentences, headings are in sentence case, and buttons name their action.

**Per page.**
- Overview: a films table with a trace, taps, median peak-to-peak, signal to noise floor, drift, stability and compensation status for every recording, plus two charts.
- Signal: the apply button and a status line now say when the charts no longer match the processing settings.
- Taps: four untitled histogram cards became one titled panel, and the per-tap table uses readable headers without a monospace face.
- Anomalies: plain feature names, sentence-case categories and a clear note that a flag is not a diagnosis.
- Drift: the controls load the stored compensation settings, axes are labelled with units, robust y-ranges stop a single outlier from flattening the plot, and a compensation that only removed a trend is labelled as such rather than as a validation.
- Experiment detail: one consolidated inspection note, the robust anomaly rate, the signal to noise floor ratio, and drift shown as "not measurable" for noise-dominated recordings.
- Optimisation: readable axis titles, the suggested composition annotated inside the plot, and the dual-axis acquisition chart split into two single-axis plots.

**Accessibility and responsiveness.** Skip link, visible focus outline, reduced-motion rule, correct heading order, labelled and keyboard-reachable table regions with unique names, labelled selects and icon buttons, contrast fixes, a mobile header with a drawer that closes on Escape, and the chart toolbar hidden on coarse pointers.

## Known limits

The pages were reviewed with the four measured recordings and two synthetic sets in the local database. Very long recording names are truncated in the picker with the full name available on hover. Dark mode uses the same token set and passed the automated checks, but it received less visual review than light mode.
