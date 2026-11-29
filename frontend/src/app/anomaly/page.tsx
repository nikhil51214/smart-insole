"use client";
import { Suspense, useEffect, useState } from "react";
import { Play } from "lucide-react";
import { toast } from "sonner";
import { Plot } from "@/components/charts/plot";
import { EmptyState, ErrorState, LoadingBlock, NeedsAnalysis, NumberField, PageHeader, Readouts, SourceTag, Spinner, StatCard } from "@/components/common/page";

const METHOD_NAMES: Record<string, string> = { isolation_forest: "Isolation Forest", lof: "Local Outlier Factor", robust_z: "Robust z-score rule" };
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Alert, Slider } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useExperimentSelection } from "@/hooks/use-experiment-selection";
import { fmt } from "@/lib/utils";
import { RecordingBar } from "@/features/recording/recording-bar";
import { featureAxis, featureName } from "@/lib/features";
import { api } from "@/services/api";
import type { AnomalyResult, PulseWave } from "@/types/api";

const FEATURES = ["peak_to_peak_v", "pulse_width_ms", "pos_neg_ratio", "energy_v2s", "snr_db", "noise_rms_v"];

function Anomaly() {
  const { experiments, experiment, dataset, select, loading, error, reload } = useExperimentSelection();
  const fsId = experiment?.latest?.feature_set_id;
  const [res, setRes] = useState<AnomalyResult | null>(null);
  const [pulses, setPulses] = useState<{ anomalous: PulseWave[]; normal: PulseWave[] } | null>(null);
  const [method, setMethod] = useState("isolation_forest");
  const [cont, setCont] = useState(0.01);
  const [zThr, setZThr] = useState<number | null>(6);
  const [thr, setThr] = useState<number | null>(null);
  const [feature, setFeature] = useState("peak_to_peak_v");
  const [busy, setBusy] = useState(false);

  const loadPulses = (id: string) => api.anomaly.pulses(id).then(setPulses).catch(() => setPulses(null));
  useEffect(() => {
    setRes(null); setPulses(null); setThr(null);
    if (!fsId) return;
    api.anomaly.latest(fsId).then((r) => { setRes(r); setMethod(r.method); }).catch(() => setRes(null));
    loadPulses(fsId);
  }, [fsId]);

  const run = async (threshold: number | null = null) => {
    if (!fsId) return;
    setBusy(true);
    try {
      const r = await api.anomaly.run(fsId, { method, contamination: cont, z_threshold: zThr ?? 6, threshold });
      setRes(r); setThr(threshold); loadPulses(fsId);
      toast.success(`${r.n_anomalies} anomalous taps (${(r.report.anomaly_fraction * 100).toFixed(1)}%)`);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  if (loading) return <LoadingBlock />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!experiments.length) return <EmptyState title="No recordings" />;
  const flags = res?.flags || [];
  const tN = res ? res.t.filter((_, i) => !flags[i]) : [];
  const tA = res ? res.t.filter((_, i) => flags[i]) : [];
  const sN = res ? res.scores.filter((_, i) => !flags[i]) : [];
  const sA = res ? res.scores.filter((_, i) => flags[i]) : [];
  const fv = res?.features[feature] || [];
  return (
    <div className="space-y-5">
      <PageHeader title="Anomaly detection" description="Flag taps that differ from their neighbours, using Isolation Forest, Local Outlier Factor or a fixed robust z-score rule. A flag is a lead to inspect, not a diagnosis." />
      <RecordingBar experiments={experiments} experiment={experiment} dataset={dataset} onSelect={select} requireAnalysis />
      {!fsId ? <NeedsAnalysis experimentId={experiment?.id} /> : (
        <div className="grid gap-4 xl:grid-cols-[300px_1fr]">
          <Card className="h-fit"><CardHeader><CardTitle>Model</CardTitle><CardDescription>Features are robust-scaled; quantised features are excluded automatically</CardDescription></CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5"><Label>Method</Label><Select value={method} onValueChange={setMethod}><SelectTrigger aria-label="Method"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="isolation_forest">Isolation Forest</SelectItem><SelectItem value="lof">Local Outlier Factor</SelectItem><SelectItem value="robust_z">Robust z-score rule</SelectItem></SelectContent></Select></div>
              {method !== "robust_z" ? (
                <div className="space-y-2"><Label>Expected anomaly fraction: {(cont * 100).toFixed(1)}%</Label>
                  <Slider aria-label="Contamination" min={0.002} max={0.1} step={0.002} value={[cont]} onValueChange={([v]) => setCont(v)} /></div>
              ) : <NumberField label="z threshold" value={zThr} onChange={setZThr} step={0.5} min={1} />}
              <Button className="w-full" onClick={() => run(null)} disabled={busy}>{busy ? <Spinner /> : <Play />}Run detection</Button>
              {res && <div className="space-y-2 border-t pt-3"><Label>Manual score threshold: {fmt(thr ?? res.threshold, 3)}</Label>
                <Slider aria-label="Score threshold" min={Math.min(...res.scores)} max={Math.max(...res.scores)} step={(Math.max(...res.scores) - Math.min(...res.scores)) / 200}
                  value={[thr ?? res.threshold]} onValueChange={([v]) => setThr(v)} onValueCommit={([v]) => run(v)} />
                <p className="text-[11px] text-muted-foreground">Default threshold for this method: {fmt(res.report.default_threshold, 3)}. Release the slider to re-score.</p></div>}
            </CardContent></Card>
          <div className="min-w-0 space-y-4">
            {!res ? <EmptyState title="No anomaly analysis yet" description="Run detection to score every tap." /> : (<>
              <Readouts className="md:grid-cols-4">
                <StatCard label="Taps analysed" value={res.report.n_taps.toLocaleString()} />
                <StatCard label="Flagged taps" value={res.n_anomalies} hint={res.report.fraction_set_by_contamination ? `${(res.report.anomaly_fraction * 100).toFixed(1)}%, fixed by the contamination setting` : `${(res.report.anomaly_fraction * 100).toFixed(2)}%`} />
                <StatCard label="Robust z-score rate" value={res.report.robust_z_rate != null ? `${(res.report.robust_z_rate * 100).toFixed(1)}%` : "–"} hint="fixed threshold; comparable between films" />
                <StatCard label="Score threshold" value={fmt(res.threshold, 3)} hint={METHOD_NAMES[res.method] ?? res.method} />
              </Readouts>
              <Alert tone="warning" title="A flag is not a diagnosis">{res.report.caution}</Alert>
              <div className="grid gap-4 lg:grid-cols-2">
                <Card><CardHeader><CardTitle>Anomaly locations over time</CardTitle></CardHeader><CardContent><Plot height={280} filename="anomaly_timeline" data={[
                  { type: "scattergl", mode: "markers", name: "Normal", x: tN, y: sN, marker: { color: "#9aa5b1", size: 3 } },
                  { type: "scattergl", mode: "markers", name: "Anomalous", x: tA, y: sA, marker: { color: "#d64545", size: 7 } }]}
                  layout={{ xaxis: { title: { text: "Time (s)" } }, yaxis: { title: { text: "Score" } }, shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: res.threshold, y1: res.threshold, line: { color: "#d64545", dash: "dash", width: 1 } }] }} /></CardContent></Card>
                <Card><CardHeader><CardTitle>Anomaly score distribution</CardTitle></CardHeader><CardContent><Plot height={280} filename="anomaly_scores" data={[
                  { type: "histogram", x: sN, name: "Normal", marker: { color: "#9aa5b1" }, nbinsx: 70 }, { type: "histogram", x: sA, name: "Anomalous", marker: { color: "#d64545" }, nbinsx: 30 }]}
                  layout={{ barmode: "overlay", xaxis: { title: { text: "Score" } }, yaxis: { title: { text: "Taps" }, type: "log", dtick: 1 },
                    shapes: [{ type: "line", yref: "paper", y0: 0, y1: 1, x0: res.threshold, x1: res.threshold, line: { color: "#d64545", dash: "dash", width: 1 } }] }} /></CardContent></Card>
                <Card><CardHeader className="flex-row items-center justify-between space-y-0"><CardTitle>Feature distribution</CardTitle>
                  <Select value={feature} onValueChange={setFeature}><SelectTrigger className="h-8 w-44 text-xs" aria-label="Feature"><SelectValue /></SelectTrigger>
                    <SelectContent>{FEATURES.map((f) => <SelectItem key={f} value={f}>{featureName(f)}</SelectItem>)}</SelectContent></Select></CardHeader>
                  <CardContent><Plot height={280} filename="feature_distribution" data={[
                    { type: "violin", y: fv.filter((_, i) => !flags[i]), name: "Normal", line: { color: "#257de0" }, box: { visible: true }, meanline: { visible: true }, points: false },
                    { type: "violin", y: fv.filter((_, i) => flags[i]), name: "Anomalous", line: { color: "#d64545" }, box: { visible: true }, points: "all", jitter: 0.4, marker: { size: 4 } }]}
                    layout={{ yaxis: { title: { text: featureAxis(feature) } }, showlegend: false }} /></CardContent></Card>
                <Card><CardHeader><CardTitle>Normal versus anomalous pulses</CardTitle><CardDescription>Processed waveform around each peak</CardDescription></CardHeader>
                  <CardContent>{pulses ? <Plot height={280} filename="pulse_shapes" data={[
                    ...pulses.normal.map((w, i) => ({ type: "scatter" as const, mode: "lines" as const, x: w.t_ms, y: w.v, name: "Normal", legendgroup: "n", showlegend: i === 0, line: { color: "rgba(37,125,224,0.55)", width: 1.2 } })),
                    ...pulses.anomalous.map((w, i) => ({ type: "scatter" as const, mode: "lines" as const, x: w.t_ms, y: w.v, name: "Anomalous", legendgroup: "a", showlegend: i === 0, line: { color: "rgba(214,69,69,0.7)", width: 1.2 },
                      hovertemplate: `tap ${w.tap_index} @ ${w.t_peak_s.toFixed(2)} s<extra></extra>` }))]}
                    layout={{ xaxis: { title: { text: "Time from peak (ms)" } }, yaxis: { title: { text: "V" } } }} /> : <Spinner />}</CardContent></Card>
              </div>
              <Card><CardHeader><CardTitle className="flex items-center gap-2">Anomaly report <SourceTag kind="model" /></CardTitle>
                <CardDescription>Judged on {res.report.features_used.map(featureName).join(", ").toLowerCase()}, each relative to its local median.{res.report.features_excluded_quantised.length ? ` Left out because sampling quantises them: ${res.report.features_excluded_quantised.map(featureName).join(", ").toLowerCase()}.` : ""}</CardDescription></CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid gap-2 md:grid-cols-2">{Object.entries(res.report.categories).map(([k, n]) => (
                    <div key={k} className="rounded-lg border p-3"><div className="flex items-center justify-between"><span className="text-sm font-medium first-letter:uppercase">{k}</span><Badge variant="destructive">{n}</Badge></div>
                      <p className="mt-1 text-xs text-muted-foreground">Possible causes (unconfirmed): {res.report.possible_causes[k]}</p></div>))}</div>
                  <Table label="Flagged taps"><THead><TR><TH>Tap</TH><TH className="text-right">Time (s)</TH><TH className="text-right">Score</TH><TH className="text-right">Vpp (V)</TH><TH>Category</TH><TH>Largest deviations (robust z)</TH></TR></THead>
                    <TBody>{res.report.top_anomalies.slice(0, 15).map((a) => <TR key={a.tap_index}><TD>{a.tap_index}</TD><TD className="text-right">{a.t_peak_s.toFixed(2)}</TD><TD className="text-right">{a.score.toFixed(3)}</TD>
                      <TD className="text-right">{a.peak_to_peak_v.toFixed(3)}</TD><TD className="first-letter:uppercase">{a.category}</TD>
                      <TD className="text-xs text-muted-foreground">{a.drivers.map((d) => `${featureName(d.feature).toLowerCase()} ${d.robust_z > 0 ? "+" : ""}${d.robust_z}`).join(", ")}</TD></TR>)}</TBody></Table>
                </CardContent></Card>
            </>)}
          </div>
        </div>
      )}
    </div>
  );
}
export default function Page() { return <Suspense fallback={<LoadingBlock />}><Anomaly /></Suspense>; }
