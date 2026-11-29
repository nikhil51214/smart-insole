"use client";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { Download, Eye, Save } from "lucide-react";
import { toast } from "sonner";
import { Plot } from "@/components/charts/plot";
import { EmptyState, ErrorState, KV, LoadingBlock, NumberField, PageHeader, SourceTag, Spinner } from "@/components/common/page";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/misc";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useExperimentSelection } from "@/hooks/use-experiment-selection";
import { colorFor, fmt } from "@/lib/utils";
import { RecordingBar } from "@/features/recording/recording-bar";
import { featureAxis } from "@/lib/features";
import { api } from "@/services/api";
import type { FeatureSet, TapFeature, TapParams, TapPreview } from "@/types/api";

const DEFAULTS: TapParams = { mode: "auto", polarity: "auto", threshold_k: 5, hysteresis_low_k: 2, prominence_k: 4, accept_k: 3, threshold_mode: "adaptive",
  adaptive_window_s: 10, min_distance_ms: null, tap_rate_hz: null, max_pulse_ms: null, edge_guard_s: 0.5 };
const HIST: [keyof TapFeature, string][] = [["peak_to_peak_v", "Peak-to-peak (V)"], ["pulse_width_ms", "Pulse width FWHM (ms)"], ["energy_v2s", "Energy (V²·s)"], ["snr_db", "Tap SNR (dB)"]];

function TapDetection() {
  const { experiments, experiment, dataset, select, loading, error, reload } = useExperimentSelection();
  const [p, setP] = useState<TapParams>(DEFAULTS);
  const [win, setWin] = useState({ start: 20, end: 26 });
  const [preview, setPreview] = useState<TapPreview | null>(null);
  const [fs, setFs] = useState<FeatureSet | null>(null);
  const [busy, setBusy] = useState<"preview" | "run" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const set = <K extends keyof TapParams>(k: K, v: TapParams[K]) => setP((x) => ({ ...x, [k]: v }));

  const doPreview = useCallback(async () => {
    if (!dataset || dataset.status !== "ready") return;
    setBusy("preview"); setErr(null);
    try { setPreview(await api.taps.preview(dataset.id, { params: p, start_s: win.start, end_s: win.end })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  }, [dataset, p, win]);

  useEffect(() => {
    setFs(null); setPreview(null); setPage(0);
    if (!dataset || dataset.status !== "ready") return;
    api.taps.latest(dataset.id).then(setFs).catch(() => setFs(null));
    doPreview();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataset?.id]);

  const run = async () => {
    if (!dataset) return;
    setBusy("run");
    try { const r = await api.taps.run(dataset.id, p); setFs(r); setPage(0); toast.success(`Saved ${r.n_taps} taps with features`, { description: "Re-run anomaly and drift analyses to use this detection." }); }
    catch (e) { toast.error("Detection failed", { description: (e as Error).message }); } finally { setBusy(null); }
  };
  const rows = fs?.features || [];
  const pageRows = useMemo(() => rows.slice(page * 25, page * 25 + 25), [rows, page]);

  if (loading) return <LoadingBlock />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!experiments.length) return <EmptyState title="No recordings" />;
  const s = fs?.summary;
  return (
    <div className="space-y-5">
      <PageHeader title="Tap detection" description="Find every tap in the recording and measure its pulse. Weak films switch to a phase-locked mode that follows the tapping rhythm." />
      <RecordingBar experiments={experiments} experiment={experiment} dataset={dataset} onSelect={select} />
      {dataset?.status !== "ready" ? <EmptyState title="Dataset not ready" /> : (
        <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
          <Card className="h-fit"><CardHeader><CardTitle>Detection parameters</CardTitle><CardDescription>Thresholds are multiples of the robust noise σ (1.4826·MAD)</CardDescription></CardHeader>
            <CardContent className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5"><Label>Mode</Label><Select value={p.mode} onValueChange={(v) => set("mode", v as TapParams["mode"])}><SelectTrigger aria-label="Mode"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="auto">Auto</SelectItem><SelectItem value="threshold">Threshold</SelectItem><SelectItem value="periodic">Periodic (phase-locked)</SelectItem></SelectContent></Select></div>
                <div className="space-y-1.5"><Label>Polarity</Label><Select value={p.polarity} onValueChange={(v) => set("polarity", v as TapParams["polarity"])}><SelectTrigger aria-label="Polarity"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="auto">Auto</SelectItem><SelectItem value="positive">Positive</SelectItem><SelectItem value="negative">Negative</SelectItem></SelectContent></Select></div>
                <NumberField label="High threshold" unit="σ" value={p.threshold_k} onChange={(v) => set("threshold_k", v ?? 5)} step={0.5} />
                <NumberField label="Hysteresis low" unit="σ" value={p.hysteresis_low_k} onChange={(v) => set("hysteresis_low_k", v ?? 2)} step={0.5} />
                <NumberField label="Prominence" unit="σ" value={p.prominence_k} onChange={(v) => set("prominence_k", v ?? 4)} step={0.5} />
                <NumberField label="Periodic accept" unit="σ" value={p.accept_k} onChange={(v) => set("accept_k", v ?? 3)} step={0.5} />
                <NumberField label="Min peak distance" unit="ms" value={p.min_distance_ms} onChange={(v) => set("min_distance_ms", v)} step={5} />
                <NumberField label="Tap rate" unit="Hz" value={p.tap_rate_hz} onChange={(v) => set("tap_rate_hz", v)} step={0.1} />
                <div className="space-y-1.5"><Label>Noise estimate</Label><Select value={p.threshold_mode} onValueChange={(v) => set("threshold_mode", v as TapParams["threshold_mode"])}><SelectTrigger aria-label="Noise estimate"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="adaptive">Adaptive</SelectItem><SelectItem value="global">Global</SelectItem></SelectContent></Select></div>
                <NumberField label="Adaptive window" unit="s" value={p.adaptive_window_s} onChange={(v) => set("adaptive_window_s", v ?? 10)} step={1} />
              </div>
              <div className="grid grid-cols-2 gap-3 border-t pt-3">
                <NumberField label="Preview from" unit="s" value={win.start} onChange={(v) => setWin((w) => ({ ...w, start: v ?? 0 }))} step={1} />
                <NumberField label="Preview to" unit="s" value={win.end} onChange={(v) => setWin((w) => ({ ...w, end: v ?? 10 }))} step={1} />
              </div>
              <div className="flex gap-2"><Button variant="outline" className="flex-1" onClick={doPreview} disabled={!!busy}>{busy === "preview" ? <Spinner /> : <Eye />}Preview</Button>
                <Button className="flex-1" onClick={run} disabled={!!busy}>{busy === "run" ? <Spinner /> : <Save />}Run &amp; save</Button></div>
              <Button variant="ghost" size="sm" className="w-full text-xs" onClick={() => setP(DEFAULTS)}>Reset to defaults</Button>
            </CardContent></Card>
          <div className="min-w-0 space-y-4">
            {err && <ErrorState message={err} />}
            <Card><CardHeader><CardTitle>Detected taps on the processed signal</CardTitle>
              <CardDescription>{preview ? `${preview.taps.length} taps in view, ${preview.params_used.mode_used} mode, ${preview.params_used.polarity_used} polarity, tap rate ${fmt(preview.params_used.tap_rate_hz_used as number, 4, "Hz")}` : "Preview to see detections"}</CardDescription></CardHeader>
              <CardContent>{preview ? <Plot height={340} filename="tap_detection" data={[
                { type: "scattergl", mode: "lines", name: "Signal", x: preview.signal.t, y: preview.signal.v, line: { color: "#64748b", width: 1 } },
                { type: "scattergl", mode: "lines", name: "Threshold (k·σ)", x: preview.threshold.t, y: preview.threshold.v, line: { color: "#d64545", width: 1, dash: "dash" } },
                { type: "scattergl", mode: "markers", name: "Detected peak", x: preview.peaks.t, y: preview.peaks.v, marker: { color: "#f47230", size: 8, symbol: "triangle-down" } }]}
                layout={{ xaxis: { title: { text: "Time (s)" } }, yaxis: { title: { text: "Voltage (V)" } } }} /> : <LoadingBlock rows={1} />}
                {preview && <p className="mt-2 text-xs text-muted-foreground">Whole-recording preview summary: {preview.summary.n_taps} taps, {preview.summary.detection_ratio ? (preview.summary.detection_ratio * 100).toFixed(1) : "–"}% of expected, median Vpp {fmt(preview.summary.median_vpp_v, 3, "V")}.</p>}</CardContent></Card>
            {fs && s ? (
              <>
                <Card><CardHeader className="flex-row items-start justify-between space-y-0"><div><CardTitle className="flex items-center gap-2">Saved detection <SourceTag kind="measured" /></CardTitle>
                  <CardDescription>{new Date(fs.created_at).toLocaleString()}</CardDescription></div>
                  <Button variant="outline" size="sm" asChild><a href={api.taps.csvUrl(fs.id)}><Download />Features CSV</a></Button></CardHeader>
                  <CardContent className="space-y-3">
                    <KV items={[["Detected taps", `${s.n_taps.toLocaleString()} of ~${s.expected_taps?.toLocaleString() ?? "?"} expected`], ["Detection mode", `${s.detection_mode} (${s.rejected_cycles} cycles rejected)`],
                      ["Median interval", fmt(s.median_interval_ms, 4, "ms")], ["Interval CV", fmt(s.interval_cv, 3)], ["Median Vpp", fmt(s.median_vpp_v, 3, "V")],
                      ["Median tap SNR", fmt(s.median_tap_snr_db, 3, "dB")], ["Taps with SNR > 10 dB", s.fraction_taps_snr_above_10db != null ? `${(s.fraction_taps_snr_above_10db * 100).toFixed(1)}%` : "–"],
                      ["Samples per pulse width", fmt(s.samples_per_pulse_width, 2)]]} />
                    {(s.joins_s?.length ?? 0) > 0 && <Alert tone="info">This analysis spans concatenated captures (join at {s.joins_s![0].toFixed(0)} s).</Alert>}
                  </CardContent></Card>
                <Card><CardHeader><CardTitle>Distributions across all taps</CardTitle>
                  <CardDescription>Width is limited by the sampling interval when pulses span only one or two samples.</CardDescription></CardHeader>
                  <CardContent className="grid gap-x-6 gap-y-2 md:grid-cols-2">{HIST.map(([k, label]) => (
                    <Plot key={k} height={220} filename={`hist_${k}`} data={[{ type: "histogram", x: rows.map((r) => r[k] as number | null), nbinsx: 60, marker: { color: colorFor(experiment?.composition_wt_pct ?? null, 0) }, name: label }]}
                      layout={{ xaxis: { title: { text: label } }, yaxis: { title: { text: "Taps" } }, showlegend: false, bargap: 0.04, margin: { t: 12 } }} />))}</CardContent></Card>
                <Card><CardHeader className="flex-row items-center justify-between space-y-0"><CardTitle>Per-tap features</CardTitle>
                  <div className="flex items-center gap-2 text-xs text-muted-foreground"><Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</Button>
                    {page * 25 + 1}–{Math.min(rows.length, page * 25 + 25)} of {rows.length}<Button size="sm" variant="outline" disabled={(page + 1) * 25 >= rows.length} onClick={() => setPage(page + 1)}>Next</Button></div></CardHeader>
                  <CardContent className="px-2"><Table label="Per-tap features"><THead><TR>{["Tap", "Time (s)", "Positive peak (V)", "Negative peak (V)", "Peak-to-peak (V)", "Rise (ms)", "Width (ms)", "Duration (ms)", "Energy (V²·s)", "Area (V·s)", "Pos/neg ratio", "Noise (mV)", "SNR (dB)"].map((h) => <TH key={h} className="text-right">{h}</TH>)}</TR></THead>
                    <TBody>{pageRows.map((r) => <TR key={r.tap_index}>{[r.tap_index, r.t_peak_s.toFixed(3), fmt(r.positive_peak_v), fmt(r.negative_peak_v), fmt(r.peak_to_peak_v), fmt(r.rise_time_ms, 2), fmt(r.pulse_width_ms, 2),
                      fmt(r.pulse_duration_ms, 3), fmt(r.energy_v2s, 2), fmt(r.area_vs, 2), fmt(r.pos_neg_ratio, 2), fmt(r.noise_rms_v * 1000, 2), fmt(r.snr_db, 3)].map((x, i) => <TD key={i} className="text-right">{x}</TD>)}</TR>)}</TBody></Table></CardContent></Card>
                <Card><CardHeader><CardTitle>Feature definitions</CardTitle></CardHeader><CardContent><dl className="grid gap-2 text-sm md:grid-cols-2">
                  {Object.entries(fs.feature_definitions).map(([k, v]) => <div key={k}><dt className="font-medium">{featureAxis(k)}</dt><dd className="text-muted-foreground">{v}</dd></div>)}</dl></CardContent></Card>
              </>
            ) : <EmptyState title="No saved detection yet" description="Preview the parameters, then click Run & save, or run the full analysis from the experiment page." />}
          </div>
        </div>
      )}
    </div>
  );
}
export default function Page() { return <Suspense fallback={<LoadingBlock />}><TapDetection /></Suspense>; }
