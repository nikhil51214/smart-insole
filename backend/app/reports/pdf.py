"""PDF report generation (ReportLab + Matplotlib). Sections are selectable."""
from __future__ import annotations

import io
from datetime import datetime, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle  # noqa: E402

PALETTE = ["#257de0", "#f47230", "#00b894", "#e09a00", "#7b61ff", "#d64545"]
styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#1b2a41"))
H2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=14, textColor=colors.HexColor("#1b2a41"), spaceBefore=10)
BODY = ParagraphStyle("B", parent=styles["BodyText"], fontSize=9.5, leading=13)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=8, textColor=colors.HexColor("#5b6770"))
WARN = ParagraphStyle("W", parent=BODY, textColor=colors.HexColor("#9a4a00"), backColor=colors.HexColor("#fff4dc"), borderPadding=4)


def _robust_ylim(ax, *arrays, lo_q=0.2, hi_q=99.8):
    """Limit the y-axis to the bulk of the data so a few spikes do not flatten the plot."""
    vals = np.concatenate([np.asarray(a, float)[np.isfinite(np.asarray(a, float))] for a in arrays if len(a)])
    if vals.size < 10:
        return
    lo, hi = np.percentile(vals, [lo_q, hi_q])
    pad = 0.08 * (hi - lo or abs(hi) or 1.0)
    ax.set_ylim(lo - pad, hi + pad)


def _section(title: str, fig) -> KeepTogether:
    return KeepTogether([Spacer(1, 6), Paragraph(f"<b>{title}</b>", BODY), _fig(fig)])


def _fig(fig) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w, h = fig.get_size_inches()
    width = 17 * cm
    return Image(buf, width=width, height=width * h / w)


def _table(rows, widths=None, header=True):
    t = Table(rows, colWidths=widths, hAlign="LEFT")
    st = [("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#dde3ea")),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2a41")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    t.setStyle(TableStyle(st))
    return t


def fmt(x, nd=3, unit=""):
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return f"{x:.{nd}g}{unit}"
    return f"{x}{unit}"


def build_report(path: str, title: str, sections: list[str], items: list[dict], comparison: dict | None) -> None:
    """items: one dict per experiment with keys exp, ds, fs, rows, ar, dm, cr, signal (t, v, y)."""
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                            title=title)
    story = [Paragraph(title, H1),
             Paragraph(f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by the Smart Insole Analytics "
                       "Platform. All values are computed from the stored recordings unless marked otherwise.", SMALL), Spacer(1, 8)]
    if any(it["exp"].is_synthetic for it in items):
        story.append(Paragraph("This report includes SYNTHETIC (generated) datasets. Synthetic results validate software, "
                               "not materials.", WARN))
    for it in items:
        exp, ds, fs, rows = it["exp"], it["ds"], it["fs"], it["rows"]
        label = f"{exp.name}" + (f" ({exp.composition_wt_pct:g} wt% BaTiO<sub>3</sub>)" if exp.composition_wt_pct is not None else "")
        story += [Paragraph(label, H2)]
        if "experiment" in sections:
            story.append(_table([["Field", "Value"], ["Composition", fmt(exp.composition_wt_pct, unit=" wt%")],
                                 ["Sensor ID", exp.sensor_id or "n/a"], ["File", ds.original_filename],
                                 ["SHA-256", ds.sha256[:16] + "..."],
                                 ["Sampling interval", fmt((ds.column_mapping or {}).get("sampling_interval_s"), unit=" s")],
                                 ["Material notes", (exp.material_notes or "n/a")[:200]],
                                 ["Synthetic", "YES" if exp.is_synthetic else "no"]], [4 * cm, 13 * cm]))
        if "data_quality" in sections and ds.inspection:
            ins = ds.inspection
            ch = ins.get("checks", {})
            story += [Spacer(1, 6), Paragraph("<b>Data quality</b>", BODY),
                      _table([["Check", "Result"], ["Rows", fmt(ins.get("n_rows"))], ["Captures (segments)", fmt(ch.get("n_segments"))],
                              ["Duplicate timestamps", f"{ch.get('duplicate_timestamps')} ({ch.get('duplicate_fraction', 0):.1%})"],
                              ["Missing/invalid values", fmt(ch.get("missing_or_invalid_values"))],
                              ["Irregular sampling", str(ch.get("irregular_sampling"))],
                              ["Potential outlier samples (>10 robust SD)", fmt(ch.get("potential_outliers"))],
                              ["Analysis window", "; ".join((fs.summary or {}).get("provenance", [])) if fs else "n/a"]],
                             [6 * cm, 11 * cm])]
            for w in ins.get("warnings", [])[:6]:
                story.append(Paragraph("&bull; " + w, SMALL))
        if not fs:
            story.append(Paragraph("No tap analysis has been run for this experiment.", BODY))
            continue
        sm = fs.summary or {}
        sig = it.get("signal")
        if "signal" in sections and sig is not None:
            t, v, y = sig
            n = min(len(t), int(5 / (t[1] - t[0])))
            fig, ax = plt.subplots(2, 1, figsize=(9, 4.2))
            ax[0].plot(t[:n], v[:n], lw=0.7, color="#9aa5b1", label="raw")
            ax[0].plot(t[:n], y[:n], lw=0.9, color=PALETTE[1], label="processed")
            ax[0].set_xlabel("Time (s)"); ax[0].set_ylabel("V"); ax[0].legend(fontsize=7, frameon=False)
            sp = sm.get("spectral", {})
            f = np.fft.rfftfreq(min(len(v), int(60 / (t[1] - t[0]))), t[1] - t[0])
            seg = v[: len(f) * 2 - 2] if len(v) >= len(f) * 2 - 2 else v
            F = np.abs(np.fft.rfft(seg - seg.mean())) * 2 / len(seg)
            fr = np.fft.rfftfreq(len(seg), t[1] - t[0])
            ax[1].semilogy(fr[1:], F[1:], lw=0.6, color=PALETTE[0])  # skip the DC bin, removed by preprocessing
            ax[1].set_ylim(max(np.percentile(F[1:], 1), 1e-9), F[1:].max() * 2)
            ax[1].set_xlabel("Frequency (Hz)"); ax[1].set_ylabel("Amplitude (V)")
            plt.tight_layout()
            story += [_section("Signal characteristics", fig),
                      Paragraph(f"Tap rate {fmt(sm.get('tap_rate_hz_estimated'))} Hz. Spectral SNR (raw) "
                                f"{fmt((sp.get('raw') or {}).get('snr_db'), 3, ' dB')}, signal-to-interference "
                                f"{fmt((sp.get('raw') or {}).get('sir_db'), 3, ' dB')}. Processing: "
                                f"{'; '.join(sm.get('preprocessing', [])) or 'none'}.", SMALL)]
        if "taps" in sections and rows:
            vpp = np.array([r["peak_to_peak_v"] for r in rows])
            tt = np.array([r["t_peak_s"] for r in rows])
            fig, ax = plt.subplots(1, 2, figsize=(9, 3))
            ax[0].plot(tt, vpp, ".", ms=1.5, color=PALETTE[0]); ax[0].set_xlabel("Time (s)"); ax[0].set_ylabel("Peak-to-peak (V)")
            _robust_ylim(ax[0], vpp)
            ax[1].hist(vpp, bins=60, range=tuple(np.percentile(vpp, [0.2, 99.8])), color=PALETTE[0], alpha=.8); ax[1].set_xlabel("Peak-to-peak (V)"); ax[1].set_ylabel("Taps")
            plt.tight_layout()
            def med(c):
                vals = [r[c] for r in rows if r[c] is not None]
                return float(np.median(vals)) if vals else None
            story += [_section("Tap detection and features", fig),
                      _table([["Metric", "Value"], ["Detected taps", f"{fs.n_taps} (mode: {sm.get('detection_mode')}, "
                                                                        f"ratio {fmt(sm.get('detection_ratio'))})"],
                              ["Median peak-to-peak", fmt(med("peak_to_peak_v"), unit=" V")],
                              ["Median positive / negative peak", f"{fmt(med('positive_peak_v'))} / {fmt(med('negative_peak_v'))} V"],
                              ["Median pulse width (FWHM)", fmt(med("pulse_width_ms"), unit=" ms")],
                              ["Median energy", fmt(med("energy_v2s"), unit=" V²s")],
                              ["Median tap SNR", fmt(med("snr_db"), unit=" dB")]], [6 * cm, 11 * cm])]
            if sm.get("resolution_warning"):
                story.append(Paragraph(sm["resolution_warning"], WARN))
        ar = it.get("ar")
        if "anomaly" in sections and ar:
            rep = ar.report
            sc = np.array(ar.scores)
            fl = np.array(ar.flags)
            tt = np.array([r["t_peak_s"] for r in rows])
            fig, ax = plt.subplots(figsize=(9, 2.4))
            ax.plot(tt[~fl], sc[~fl], ".", ms=1.5, color="#9aa5b1"); ax.plot(tt[fl], sc[fl], "o", ms=3, color=PALETTE[5])
            ax.axhline(ar.threshold, color=PALETTE[5], lw=0.8, ls="--"); ax.set_xlabel("Time (s)"); ax.set_ylabel("Score")
            plt.tight_layout()
            story += [_section("Anomaly detection", fig),
                      Paragraph(f"Method {ar.method}; {ar.n_anomalies} of {len(rows)} taps flagged ({rep.get('anomaly_fraction', 0):.1%}). "
                                f"Categories: {', '.join(f'{k} ({v})' for k, v in (rep.get('categories') or {}).items()) or 'none'}.", SMALL),
                      Paragraph(rep.get("caution", ""), SMALL)]
        dm = it.get("dm")
        if "drift" in sections and dm:
            an = dm.analysis
            mw = an["moving_window"]
            tt = np.array([r["t_peak_s"] for r in rows]); vv = np.array([r[dm.metric] for r in rows], float)
            fig, ax = plt.subplots(figsize=(9, 3))
            ax.plot(tt, vv, ".", ms=1.2, color="#c9d1da")
            ax.plot(mw["t"], mw["median"], color=PALETTE[0], lw=1.5, label="moving median")
            p = dm.params
            for j in an.get("joins_s", []):
                ax.axvline(j, color="k", ls=":", lw=0.8)
            _robust_ylim(ax, vv)
            ax.set_xlabel("Time (s)"); ax.set_ylabel(dm.metric); ax.legend(fontsize=7, frameon=False)
            plt.tight_layout()
            wc = an["window_change"]
            ci = wc.get("ci95") or [None, None]
            story += [_section("Drift analysis", fig),
                      _table([["Quantity", "Value"],
                              ["First vs last window change", f"{fmt(wc.get('pct'), 3, '%')} (95% CI {fmt(ci[0], 3)} to {fmt(ci[1], 3)}%)"],
                              ["Trend (Theil-Sen)", fmt(an["trend_slope"].get("slope_pct_per_100s"), 3, " %/100 s")],
                              ["Selected model (BIC)", dm.model_type],
                              ["Initial amplitude", fmt(p.get("initial_amplitude"))],
                              ["Stabilised amplitude", fmt(p.get("stabilized_amplitude"))],
                              ["Time constant", fmt(p.get("tau_s"), 3, " s")],
                              ["Stability", an["stability"]["label"]]], [6 * cm, 11 * cm]),
                      Paragraph(an["stability"]["explanation"], SMALL)]
            if p.get("tau_warning"):
                story.append(Paragraph(p["tau_warning"], WARN))
            for w in an.get("amplitude_warnings", []):
                story.append(Paragraph(w, WARN))
            if an.get("join_warning"):
                story.append(Paragraph(an["join_warning"], WARN))
        cr = it.get("cr")
        if "compensation" in sections and cr:
            se = cr.series
            fig, ax = plt.subplots(figsize=(9, 3))
            ax.plot(se["t"], se["raw"], ".", ms=1, color="#c9d1da", label="raw")
            ax.plot(se["t"], se["compensated"], ".", ms=1, color=PALETTE[2], label="compensated")
            ax.axvline(se["held_out_start_s"], color="k", ls="--", lw=0.8)
            _robust_ylim(ax, se["raw"], se["compensated"])
            ax.set_xlabel("Time (s)"); ax.legend(fontsize=7, frameon=False, markerscale=6)
            plt.tight_layout()
            m = cr.metrics
            hb, ha = m["held_out"]["before"], m["held_out"]["after"]
            story += [_section(f"Drift compensation ({cr.method}; held-out segment right of the dashed line)", fig),
                      _table([["Held-out segment", "Before", "After"],
                              ["Trend (%/100 s)", fmt(hb["slope_pct_per_100s"]), fmt(ha["slope_pct_per_100s"])],
                              ["CV (%)", fmt(hb["cv_pct"]), fmt(ha["cv_pct"])],
                              ["Tap-to-tap CV (%)", fmt(hb["tap_to_tap_cv_pct"]), fmt(ha["tap_to_tap_cv_pct"])]],
                             [6 * cm, 5.5 * cm, 5.5 * cm]),
                      Paragraph(m["verdict"], BODY)]
        story.append(Spacer(1, 10))
    if "comparison" in sections and comparison:
        story += [PageBreak(), Paragraph("Material comparison", H2), Paragraph(comparison["methodology"], SMALL),
                  Paragraph(comparison["caution"], WARN), Spacer(1, 4)]
        rows_ = [["Rank", "Experiment", "wt%", "Median Vpp (V)", "Drift (%)", "Repeatability CV (%)", "Score"]]
        for r in comparison["ranking"]:
            m = r["metrics"]
            rows_.append([r["rank"], r["name"][:28], fmt(r["composition_wt_pct"]), fmt(m.get("median_peak_to_peak_v")),
                          fmt(m.get("drift_pct"), 3), fmt(m.get("repeatability_cv_pct"), 3), f"{r['score']:.2f}"])
        for r in comparison.get("unranked", []):
            m = r["metrics"]
            rows_.append(["not ranked", r["name"][:28], fmt(r["composition_wt_pct"]), fmt(m.get("median_peak_to_peak_v")),
                          "n/m", "n/m", "n/m"])
        story.append(_table(rows_))
        for w in comparison.get("warnings", []):
            story.append(Paragraph(w, SMALL))
    if "limitations" in sections:
        story += [Paragraph("Scientific limitations", H2)]
        for txt in [
            "One recording per composition: differences include sample-to-sample and recording-to-recording variation; no "
            "composition is established as optimal.",
            "No independent applied-force reference was recorded, so sensitivity drift cannot be separated from changes in "
            "the force delivered by the tapping mechanism.",
            "Sampling at 2-4 ms resolves pulses with only one or two samples at half height; rise time, pulse width and peak "
            "amplitude are limited by the sampling interval.",
            "Mains (50 Hz) interference is comparable to or larger than the tapping signal for several recordings. It is "
            "removed by least-squares subtraction at the tracked mains frequency, which distorts narrow pulses less than a notch filter.",
            "Per-tap peak-to-peak voltage includes a noise floor (the peak-to-peak of noise alone) and depends on where the "
            "sampling instants fall on each narrow pulse; drift magnitudes are attenuated when the amplitude is within a few "
            "times the noise floor.",
            "Anomaly categories are hypotheses; physical inspection is required before attributing an anomaly to a cause.",
            "The data are tapping recordings, not human walking; no gait model has been trained or validated.",
        ]:
            story.append(Paragraph("&bull; " + txt, BODY))
    if "conclusions" in sections:
        story += [Paragraph("Conclusions", H2)]
        for it in items:
            if not it.get("fs"):
                continue
            sm = it["fs"].summary or {}
            dm = it.get("dm")
            cr = it.get("cr")
            line = (f"<b>{it['exp'].name}</b>: median peak-to-peak {fmt(sm.get('median_vpp_v'))} V over {it['fs'].n_taps} taps; ")
            if dm:
                line += f"output {dm.analysis['stability']['label']} ({fmt(dm.analysis['window_change'].get('pct'), 3, '%')}); "
            if cr:
                imp = cr.metrics.get("improves_stability")
                line += ("drift model extrapolates to held-out data." if imp is True else
                         "compensation cannot be validated with these data (see the compensation section)." if imp is None else
                         "compensation did not show a validated improvement.")
            diag = sm.get("amplitude_diagnostics") or {}
            for w in diag.get("warnings", []):
                line += f" <i>{w}</i>"
            story.append(Paragraph(line, BODY))
    doc.build(story)
