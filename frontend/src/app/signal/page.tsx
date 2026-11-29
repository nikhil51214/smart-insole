"use client";
import { Suspense, useCallback, useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Plot } from "@/components/charts/plot";
import { EmptyState, ErrorState, KV, LoadingBlock, NumberField, PageHeader, SourceTag, Spinner } from "@/components/common/page";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Switch } from "@/components/ui/misc";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PipelineEditor, STEP_DEFAULTS } from "@/features/signal/pipeline-editor";
import { useExperimentSelection } from "@/hooks/use-experiment-selection";
import { downloadBlob, fmt } from "@/lib/utils";
import { RecordingBar } from "@/features/recording/recording-bar";
import { api } from "@/services/api";
import type { FilterStep, SignalView, Spectrum } from "@/types/api";

function SignalAnalysis() {
  const { experiments, experiment, dataset, select, loading, error, reload } = useExperimentSelection();
  const [steps, setSteps] = useState<FilterStep[]>([{ ...STEP_DEFAULTS.mains_subtract }, { ...STEP_DEFAULTS.baseline }]);
  const [range, setRange] = useState<{ start: number | null; end: number | null }>({ start: 0, end: 10 });
  const [view, setView] = useState<SignalView | null>(null);
  const [spec, setSpec] = useState<Spectrum | null>(null);
  const [method, setMethod] = useState<"welch" | "fft">("welch");
  const [showRaw, setShowRaw] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [appliedKey, setAppliedKey] = useState<string | null>(null);
  const currentKey = JSON.stringify([dataset?.id, steps, range]);
  const dirty = appliedKey !== null && appliedKey !== currentKey;
  const ready = dataset?.status === "ready";

  const load = useCallback(async () => {
    if (!dataset || dataset.status !== "ready") return;
    setBusy(true); setErr(null);
    try {
      const [v, s] = await Promise.all([
        api.datasets.signal(dataset.id, { steps, start_s: range.start, end_s: range.end, max_points: 5000, include_raw: true }),
        api.datasets.spectrum(dataset.id, { steps, method, seconds: 60 }),
      ]);
      setView(v); setSpec(s); setAppliedKey(JSON.stringify([dataset.id, steps, range]));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }, [dataset, steps, range, method]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [dataset?.id, method]);

  const exportCsv = async () => {
    if (!dataset) return;
    try { downloadBlob(await api.datasets.exportSignal(dataset.id, { steps, start_s: range.start, end_s: range.end }), `${dataset.original_filename.replace(/\.[^.]+$/, "")}_processed.csv`); }
    catch (e) { toast.error((e as Error).message); }
  };

  if (loading) return <LoadingBlock />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!experiments.length) return <EmptyState title="No recordings" description="Upload a dataset to analyse its signal." />;
  const joins = view?.joins_s || [];
  const shapes = joins.map((j) => ({ type: "line" as const, x0: j, x1: j, yref: "paper" as const, y0: 0, y1: 1, line: { dash: "dot" as const, width: 1, color: "#888" } }));
  return (
    <div className="space-y-5">
      <PageHeader title="Signal analysis" description="Inspect the raw and processed signal in time and frequency. Filters change only this view, never the stored recording." />
      <RecordingBar experiments={experiments} experiment={experiment} dataset={dataset} onSelect={select} />
      {!ready ? <EmptyState title="Dataset not ready" description="Confirm the column mapping on the experiment page first." /> : (
        <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
          <Card className="h-fit"><CardHeader><CardTitle>Processing</CardTitle><CardDescription>Steps run top to bottom. Reorder, switch off or add steps, then apply.</CardDescription></CardHeader>
            <CardContent className="space-y-4">
              <PipelineEditor steps={steps} onChange={setSteps} />
              <div className="grid grid-cols-2 gap-2">
                <NumberField label="From" unit="s" value={range.start} onChange={(v) => setRange((r) => ({ ...r, start: v }))} step={1} min={0} />
                <NumberField label="To" unit="s" value={range.end} onChange={(v) => setRange((r) => ({ ...r, end: v }))} step={1} min={0} />
              </div>
              <div className="flex gap-2"><Button className="flex-1" onClick={load} disabled={busy}>{busy ? <Spinner /> : <RefreshCw />}{dirty ? "Apply changes" : "Apply"}</Button>
                <Button variant="outline" onClick={exportCsv} aria-label="Export processed signal as CSV"><Download />CSV</Button></div>
              <p className="text-xs text-muted-foreground" aria-live="polite">{dirty ? "The charts show the previous settings until you apply." : "Charts match these settings."}</p>
              {view && <ul className="list-disc space-y-1 pl-4 text-xs text-muted-foreground">{view.provenance.map((p) => <li key={p}>{p}</li>)}</ul>}
            </CardContent></Card>
          <div className="min-w-0 space-y-4">
            {err && <ErrorState message={err} />}
            <Card><CardHeader className="flex-row items-center justify-between space-y-0"><div><CardTitle>Time domain</CardTitle>
              <CardDescription>{view ? `${view.range[0].toFixed(1)} to ${view.range[1].toFixed(1)} s at ${view.fs} Hz${view.decimated ? ", min/max decimated for display" : ""}` : "…"}</CardDescription></div>
              <label className="flex items-center gap-2 text-xs text-muted-foreground"><Switch checked={showRaw} onCheckedChange={setShowRaw} aria-label="Show raw" />Raw</label></CardHeader>
              <CardContent>{view ? <Plot height={360} filename="signal_time" data={[
                ...(showRaw && view.raw ? [{ type: "scattergl" as const, mode: "lines" as const, name: "Raw", x: view.raw.t, y: view.raw.v, line: { color: "#9aa5b1", width: 1 } }] : []),
                { type: "scattergl", mode: "lines", name: "Processed", x: view.processed.t, y: view.processed.v, line: { color: "#f47230", width: 1.2 } }]}
                layout={{ xaxis: { title: { text: "Time (s)" }, rangeslider: { visible: true, thickness: 0.08 } }, yaxis: { title: { text: "Voltage (V)" } }, shapes }} /> : <LoadingBlock rows={1} />}
                {view && <p className="mt-2 text-xs text-muted-foreground">Steps: {view.applied_steps.join(" → ") || "none"}</p>}</CardContent></Card>
            <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
              <Card><CardHeader className="flex-row items-center justify-between space-y-0"><div><CardTitle>Frequency domain</CardTitle><CardDescription>First 60 s, in {spec?.unit}</CardDescription></div>
                <Tabs value={method} onValueChange={(v) => setMethod(v as "welch" | "fft")}><TabsList><TabsTrigger value="welch">Welch PSD</TabsTrigger><TabsTrigger value="fft">FFT</TabsTrigger></TabsList><TabsContent value={method} /></Tabs></CardHeader>
                <CardContent>{spec ? <Plot height={320} filename="spectrum" data={[
                  { type: "scattergl", mode: "lines", name: "Raw", x: spec.raw.f, y: spec.raw.a, line: { color: "#9aa5b1", width: 1 } },
                  { type: "scattergl", mode: "lines", name: "Processed", x: spec.processed.f, y: spec.processed.a, line: { color: "#257de0", width: 1.2 } }]}
                  layout={{ xaxis: { title: { text: "Frequency (Hz)" } }, yaxis: { title: { text: spec.unit }, type: "log" },
                    shapes: [spec.mains_frequency_hz, spec.tap_frequency_hz].filter(Boolean).map((f, i) => ({ type: "line" as const, x0: f as number, x1: f as number, yref: "paper" as const, y0: 0, y1: 1,
                      line: { dash: "dash" as const, width: 1, color: i === 0 ? "#d64545" : "#00b894" } })) }} /> : <LoadingBlock rows={1} />}</CardContent></Card>
              <Card><CardHeader><CardTitle className="flex items-center justify-between">Noise &amp; SNR <SourceTag kind="measured" /></CardTitle></CardHeader>
                <CardContent className="space-y-3">{spec && view ? <>
                  <KV cols={1} items={[["Tap rate", fmt(spec.tap_frequency_hz, 4, "Hz")], ["SNR raw", fmt(spec.snr.raw.snr_db, 3, "dB")], ["SNR processed", fmt(spec.snr.processed.snr_db, 3, "dB")],
                    ["SIR raw", fmt(spec.snr.raw.sir_db, 3, "dB")], ["SIR processed", fmt(spec.snr.processed.sir_db, 3, "dB")],
                    ["Raw std (range)", fmt(view.stats.raw_std * 1000, 3, "mV")], ["Processed std (range)", fmt(view.stats.processed_std * 1000, 3, "mV")]]} />
                  <p className="text-[11px] leading-relaxed text-muted-foreground">{spec.snr.definition}</p>
                  {spec.snr.raw.sir_db !== null && spec.snr.raw.sir_db < 0 && <Alert tone="warning">Mains interference carries more power than the tapping signal in the raw recording.</Alert>}
                </> : <Spinner />}</CardContent></Card>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Page() { return <Suspense fallback={<LoadingBlock />}><SignalAnalysis /></Suspense>; }
