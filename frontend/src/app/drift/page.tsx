"use client";
import { Suspense, useEffect, useState } from "react";
import { Play, Scale } from "lucide-react";
import { toast } from "sonner";
import { Plot } from "@/components/charts/plot";
import { EmptyState, ErrorState, KV, LoadingBlock, NeedsAnalysis, NumberField, PageHeader, Readouts, SourceTag, Spinner, StatCard } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Alert, Slider } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useExperimentSelection } from "@/hooks/use-experiment-selection";
import { fmt, pct, robustRange } from "@/lib/utils";
import { RecordingBar } from "@/features/recording/recording-bar";
import { api } from "@/services/api";
import type { CompareRow, CompensationResult, DriftResult } from "@/types/api";

const METRICS = [["peak_to_peak_v", "Peak-to-peak voltage"], ["positive_peak_v", "Positive peak"], ["negative_peak_v", "Negative peak (magnitude)"], ["energy_v2s", "Pulse energy"], ["area_vs", "Pulse area"]];
const METRIC_AXIS: Record<string, string> = { peak_to_peak_v: "Peak-to-peak (V)", positive_peak_v: "Positive peak (V)", negative_peak_v: "Negative peak magnitude (V)", energy_v2s: "Energy (V²·s)", area_vs: "Area (V·s)" };
const METHODS = [["moving_reference", "Moving reference (causal)"], ["kalman", "Kalman gain tracker (causal)"], ["model_gain", "Model-based gain (extrapolated)"], ["robust_normalization", "Robust normalization (causal)"]];
const stabTone = (l: string) => (l === "stable" ? "success" : l === "settling" || l === "decreasing" ? "warning" : l === "not measurable" ? "secondary" : "destructive");

function Drift() {
  const { experiments, experiment, dataset, select, loading, error, reload } = useExperimentSelection();
  const fsId = experiment?.latest?.feature_set_id;
  const [dr, setDr] = useState<DriftResult | null>(null);
  const [cr, setCr] = useState<CompensationResult | null>(null);
  const [cmp, setCmp] = useState<CompareRow[] | null>(null);
  const [metric, setMetric] = useState("peak_to_peak_v");
  const [win, setWin] = useState<number | null>(50);
  const [mw, setMw] = useState<number | null>(20);
  const [method, setMethod] = useState("moving_reference");
  const [model, setModel] = useState("exponential");
  const [calib, setCalib] = useState(0.5);
  const [refWin, setRefWin] = useState<number | null>(30);
  const [curves, setCurves] = useState<Record<string, boolean>>({ constant: false, linear: true, exponential: true });
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    setDr(null); setCr(null); setCmp(null);
    if (!fsId) return;
    // show the stored result with the controls set to the method that produced it
    api.drift.latest(fsId).then((d) => { setDr(d); setMetric(d.metric); return api.drift.latestCompensation(d.id).then((c) => {
      setCr(c); setMethod(c.method);
      const info = c.metrics.info as Record<string, unknown>;
      if (typeof info.model === "string") setModel(info.model);
      if (typeof c.metrics.info.calibration_fraction === "number") setCalib(c.metrics.info.calibration_fraction as number);
    }).catch(() => null); }).catch(() => null);
  }, [fsId]);

  const runDrift = async () => {
    if (!fsId) return;
    setBusy("drift");
    try { const d = await api.drift.run(fsId, { metric, window_s: win ?? 50, moving_window_s: mw ?? 20 }); setDr(d); setCr(null); setCmp(null); toast.success(`Selected model: ${d.model_type}`); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const runComp = async () => {
    if (!dr) return;
    setBusy("comp");
    try { setCr(await api.drift.compensate(dr.id, { method, model: method === "model_gain" ? model : null, calibration_fraction: calib, window_s: refWin ?? 30 })); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const compareAll = async () => {
    if (!dr) return;
    setBusy("cmp");
    try { setCmp((await api.drift.compareMethods(dr.id)).methods); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (loading) return <LoadingBlock />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!experiments.length) return <EmptyState title="No recordings" />;
  const a = dr?.analysis;
  const m = cr?.metrics;
  const joins = a?.joins_s || [];
  return (
    <div className="space-y-5">
      <PageHeader title="Drift and compensation" description="Measure how the output changes over the recording, fit settling or conditioning models, and test compensation on the half of the data it never saw." />
      <RecordingBar experiments={experiments} experiment={experiment} dataset={dataset} onSelect={select} requireAnalysis extraCaveats={[dr?.analysis.join_warning]} />
      {!fsId ? <NeedsAnalysis experimentId={experiment?.id} /> : (
        <div className="space-y-4">
          <Card><CardContent className="flex flex-wrap items-end gap-3 p-4">
            <div className="w-56 space-y-1.5"><Label>Metric</Label><Select value={metric} onValueChange={setMetric}><SelectTrigger aria-label="Metric"><SelectValue /></SelectTrigger>
              <SelectContent>{METRICS.map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent></Select></div>
            <div className="w-36"><NumberField label="Comparison window" unit="s" value={win} onChange={setWin} step={5} /></div>
            <div className="w-36"><NumberField label="Moving window" unit="s" value={mw} onChange={setMw} step={5} /></div>
            <Button onClick={runDrift} disabled={!!busy}>{busy === "drift" ? <Spinner /> : <Play />}Analyse drift</Button>
          </CardContent></Card>
          {!dr || !a ? <EmptyState title="No drift analysis yet" /> : (<>
            <Alert tone="info" title="What drift means here">{a.limitation}</Alert>
            <Readouts className="md:grid-cols-5">
              <StatCard label="Change, first vs last window" value={pct(a.window_change.pct)} hint={a.window_change.ci95 ? `95% CI ${pct(a.window_change.ci95[0])} to ${pct(a.window_change.ci95[1])}` : undefined} />
              <StatCard label="Robust trend" value={a.trend_slope.slope_pct_per_100s == null ? "–" : `${a.trend_slope.slope_pct_per_100s.toFixed(2)}`} hint="% per 100 s (Theil–Sen)" />
              <StatCard label="Selected model" value={<span className="capitalize">{dr.model_type}</span>} hint="lowest BIC, margin 10" />
              <StatCard label="Stability" value={<span className="capitalize">{a.stability.label}</span>} tone={a.stability.label === "stable" ? undefined : "warning"} hint={a.stability.explanation} />
              <StatCard label="Effective sample size" value={Math.round(a.fit.effective_sample_size).toLocaleString()} hint={`of ${a.fit.n_taps.toLocaleString()} taps, allowing for autocorrelation`} />
            </Readouts>
            <div className="grid gap-4 lg:grid-cols-[1fr_400px]">
              <Card><CardHeader className="flex-row items-center justify-between space-y-0"><div><CardTitle className="flex items-center gap-2">Sensitivity over time <SourceTag kind="measured" /></CardTitle>
                <CardDescription>Per-tap values, moving median ({a.moving_window.window_s} s) and fitted models</CardDescription></div>
                <div className="flex gap-1">{Object.keys(curves).map((k) => <Button key={k} size="sm" variant={curves[k] ? "secondary" : "ghost"} className="h-7 text-xs capitalize" onClick={() => setCurves((c) => ({ ...c, [k]: !c[k] }))}>{k}</Button>)}</div></CardHeader>
                <CardContent><Plot height={360} filename="drift" data={[
                  { type: "scattergl", mode: "markers", name: "Per tap", x: dr.series.t, y: dr.series.v, marker: { color: "rgba(100,116,139,0.35)", size: 3 } },
                  { type: "scatter", mode: "lines", name: "Moving median", x: a.moving_window.t, y: a.moving_window.median, line: { color: "#257de0", width: 2.5 } },
                  ...Object.entries(dr.curves).filter(([k]) => curves[k]).map(([k, c]) => ({ type: "scatter" as const, mode: "lines" as const, name: `${k} fit${k === dr.model_type ? " (selected)" : ""}`, x: c.t, y: c.v,
                    line: { width: k === dr.model_type ? 2.5 : 1.5, dash: (k === dr.model_type ? "solid" : "dash") as "solid" | "dash", color: { constant: "#9aa5b1", linear: "#7b61ff", exponential: "#f47230" }[k] } }))]}
                  layout={{ xaxis: { title: { text: "Time (s)" } }, yaxis: { title: { text: METRIC_AXIS[dr.metric] ?? dr.metric }, range: robustRange(dr.series.v) },
                    shapes: joins.map((j) => ({ type: "line" as const, x0: j, x1: j, yref: "paper" as const, y0: 0, y1: 1, line: { dash: "dot" as const, color: "#888", width: 1 } })) }} /></CardContent></Card>
              <Card><CardHeader><CardTitle className="flex items-center gap-2">Fitted parameters <SourceTag kind="model" /></CardTitle><CardDescription>{dr.params.bootstrap?.method}, block {dr.params.bootstrap?.block_length_taps} taps</CardDescription></CardHeader>
                <CardContent className="space-y-3">
                  <KV cols={1} items={[["Initial amplitude", fmt(dr.params.initial_amplitude, 4)], ["Amplitude at window end", fmt(dr.params.final_amplitude_in_window, 4)],
                    ["Model drift over window", `${pct(dr.params.drift_pct_in_window)}${dr.params.ci95?.drift_pct_in_window ? ` [${pct(dr.params.ci95.drift_pct_in_window[0])}, ${pct(dr.params.ci95.drift_pct_in_window[1])}]` : ""}`],
                    ["Stabilised amplitude", dr.params.stabilized_amplitude == null ? "n/a" : `${fmt(dr.params.stabilized_amplitude, 4)}${dr.params.ci95?.stabilized_amplitude ? ` [${fmt(dr.params.ci95.stabilized_amplitude[0], 3)}, ${fmt(dr.params.ci95.stabilized_amplitude[1], 3)}]` : ""}`],
                    ["Time constant τ", dr.params.tau_s == null ? "n/a" : `${fmt(dr.params.tau_s, 3, "s")}${dr.params.ci95?.tau_s ? ` [${fmt(dr.params.ci95.tau_s[0], 3)}, ${fmt(dr.params.ci95.tau_s[1], 3)}]` : ""}`],
                    ["Settling to 2%", fmt(dr.params.time_to_within_2pct_s, 3, "s")]]} />
                  {dr.params.tau_warning && <Alert tone="warning">{dr.params.tau_warning}</Alert>}
                  <Table label="Drift model fits"><THead><TR><TH>Model</TH><TH className="text-right">R²</TH><TH className="text-right">RMSE</TH><TH className="text-right" title="BIC minus the lowest BIC; lower is better">ΔBIC</TH></TR></THead>
                    <TBody>{Object.entries(dr.fit_stats).map(([k, f]) => <TR key={k} className={k === dr.model_type ? "bg-accent/60" : ""}><TD className="capitalize">{k}</TD>
                      <TD className="text-right">{f.r2.toFixed(3)}</TD><TD className="text-right">{fmt(f.rmse, 3)}</TD><TD className="text-right">{(f.bic - Math.min(...Object.values(dr.fit_stats).map((x) => x.bic))).toFixed(1)}</TD></TR>)}</TBody></Table>
                  {a.baseline_drift && <p className="text-xs text-muted-foreground">Baseline drift: {fmt(a.baseline_drift.total_change_v != null ? a.baseline_drift.total_change_v * 1000 : null, 3, "mV")} over the window.</p>}
                </CardContent></Card>
            </div>
            <Card><CardHeader><CardTitle>Wear compensation</CardTitle><CardDescription>Judged on a held-out segment: the second part of the recording that the method's parameters never used</CardDescription></CardHeader>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap items-end gap-3">
                  <div className="w-64 space-y-1.5"><Label>Method</Label><Select value={method} onValueChange={setMethod}><SelectTrigger aria-label="Compensation method"><SelectValue /></SelectTrigger>
                    <SelectContent>{METHODS.map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent></Select></div>
                  {method === "model_gain" && <div className="w-40 space-y-1.5"><Label>Model</Label><Select value={model} onValueChange={setModel}><SelectTrigger aria-label="Model"><SelectValue /></SelectTrigger>
                    <SelectContent><SelectItem value="exponential">Exponential</SelectItem><SelectItem value="linear">Linear</SelectItem></SelectContent></Select></div>}
                  <div className="w-48 space-y-2"><Label>Calibration segment: {(calib * 100).toFixed(0)}%</Label><Slider aria-label="Calibration fraction" min={0.2} max={0.9} step={0.05} value={[calib]} onValueChange={([v]) => setCalib(v)} /></div>
                  {method !== "model_gain" && <div className="w-36"><NumberField label="Reference window" unit="s" value={refWin} onChange={setRefWin} step={5} /></div>}
                  <Button onClick={runComp} disabled={!!busy}>{busy === "comp" ? <Spinner /> : <Play />}Compensate</Button>
                  <Button variant="outline" onClick={compareAll} disabled={!!busy}>{busy === "cmp" ? <Spinner /> : <Scale />}Compare all methods</Button>
                </div>
                {cr && m && (<>
                  <Alert tone={m.improves_stability === true ? "success" : m.improves_stability == null ? "info" : "warning"} title={m.improves_stability === true ? "Drift model extrapolates to held-out data" : m.improves_stability == null ? "Cannot be validated with these data" : "No validated improvement"}>{m.verdict}</Alert>
                  {m.info.assumption_warning && <Alert tone="warning">{String(m.info.assumption_warning)}</Alert>}
                  <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
                    <Plot height={340} filename="compensation" data={[
                      { type: "scattergl", mode: "markers", name: "Raw response", x: cr.series.t, y: cr.series.raw, marker: { color: "rgba(100,116,139,0.35)", size: 3 } },
                      { type: "scattergl", mode: "markers", name: "Compensated", x: cr.series.t, y: cr.series.compensated, marker: { color: "rgba(0,184,148,0.45)", size: 3 } },
                      { type: "scatter", mode: "lines", name: "Estimated drift trend", x: cr.series.t, y: cr.series.trend, line: { color: "#f47230", width: 2 } }]}
                      layout={{ xaxis: { title: { text: "Time (s)" } }, yaxis: { title: { text: METRIC_AXIS[dr.metric] ?? dr.metric }, range: robustRange([...cr.series.raw, ...cr.series.compensated]) },
                        shapes: [{ type: "rect", xref: "x", yref: "paper", x0: cr.series.held_out_start_s, x1: cr.series.t[cr.series.t.length - 1], y0: 0, y1: 1, fillcolor: "rgba(37,125,224,0.06)", line: { width: 0 } }],
                        annotations: [{ x: cr.series.held_out_start_s, y: 1, yref: "paper", text: "held-out", showarrow: false, xanchor: "left", font: { size: 11, color: "#257de0" } }] }} />
                    <div><Table label="Held-out segment check"><THead><TR><TH>Held-out segment</TH><TH className="text-right">Before</TH><TH className="text-right">After</TH></TR></THead>
                      <TBody>{([["Drift trend (%/100 s)", "slope_pct_per_100s"], ["First vs last window (%)", "first_last_pct"], ["Coefficient of variation (%)", "cv_pct"],
                        ["Robust CV (%)", "robust_cv_pct"], ["Tap-to-tap CV (%)", "tap_to_tap_cv_pct"]] as const).map(([l, k]) => (
                        <TR key={k}><TD>{l}</TD><TD className="text-right">{fmt(m.held_out.before[k], 3)}</TD><TD className="text-right">{fmt(m.held_out.after[k], 3)}</TD></TR>))}
                        <TR><TD>{m.improves_stability === true ? "Drift reduction" : "Trend removed (not a validation)"}</TD><TD colSpan={2} className="text-right font-medium">{pct(m.drift_trend_reduction_pct_held_out, 0, false)}</TD></TR>
                        <TR><TD>Tap-to-tap variability ratio</TD><TD colSpan={2} className="text-right font-medium">{fmt(m.tap_to_tap_variability_ratio_held_out, 3)}</TD></TR></TBody></Table>
                      <p className="mt-3 text-xs text-muted-foreground">{String(m.info.note || "")}</p></div>
                  </div></>)}
                {cmp && <Table label="Compensation method comparison"><THead><TR><TH>Method</TH><TH className="text-right">Held-out trend before</TH><TH className="text-right">After</TH><TH className="text-right">Drift reduction</TH><TH className="text-right">Tap-to-tap ratio</TH><TH>Validated</TH></TR></THead>
                  <TBody>{cmp.map((r) => <TR key={r.method + r.model}><TD>{r.method.replace("_", " ")}{r.model ? ` (${r.model})` : ""}</TD><TD className="text-right">{fmt(r.held_out_slope_before, 3)}</TD>
                    <TD className="text-right">{fmt(r.held_out_slope_after, 3)}</TD><TD className="text-right">{pct(r.drift_reduction_pct, 0, false)}</TD><TD className="text-right">{fmt(r.tap_to_tap_ratio, 3)}</TD>
                    <TD>{r.error ? <Badge variant="secondary">error</Badge> : r.improves_stability === true ? <Badge variant="success">yes</Badge> : r.improves_stability == null ? <Badge variant="secondary">not testable</Badge> : <Badge variant="warning">no</Badge>}</TD></TR>)}</TBody></Table>}
              </CardContent></Card>
          </>)}
        </div>
      )}
    </div>
  );
}
export default function Page() { return <Suspense fallback={<LoadingBlock />}><Drift /></Suspense>; }
