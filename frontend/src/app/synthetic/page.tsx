"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { FlaskConical, Play } from "lucide-react";
import { toast } from "sonner";
import { Plot } from "@/components/charts/plot";
import { KV, NumberField, PageHeader, SourceTag, Spinner, SyntheticBadge } from "@/components/common/page";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useApi } from "@/hooks/use-api";
import { fmt } from "@/lib/utils";
import { api } from "@/services/api";

const INIT = { name: "Synthetic tapping signal", n_taps: 2000, tap_rate_hz: 8, sampling_ms: 4, pulse_amplitude_v: 0.5, noise_std_v: 0.03, drift_pct: -5,
  drift_tau_s: 60, drift_type: "exponential", interference_freq_hz: 50, interference_amp_v: 0.03, gain_variation_pct: 3, anomaly_probability: 0.005, seed: 42, template: "__parametric__" };

export default function SyntheticPage() {
  const exps = useApi(() => api.experiments.list(), []);
  const [p, setP] = useState(INIT);
  const [created, setCreated] = useState<{ experiment_id: string; template: string } | null>(null);
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof api.synthetic.preview>> | null>(null);
  const [evalRes, setEvalRes] = useState<Record<string, Record<string, unknown>> | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const num = (k: keyof typeof INIT) => (v: number | null) => setP((x) => ({ ...x, [k]: v ?? 0 }));
  const real = useMemo(() => (exps.data || []).filter((e) => !e.is_synthetic && e.latest?.feature_set_id), [exps.data]);
  const generate = async () => {
    setBusy("gen"); setEvalRes(null);
    try {
      const r = await api.synthetic.create({ ...p, sampling_interval_s: p.sampling_ms / 1000, template_experiment_id: p.template === "__parametric__" ? null : p.template });
      setCreated(r); setPreview(await api.synthetic.preview(r.experiment_id)); toast.success("Synthetic dataset generated", { description: r.template });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const evaluate = async () => {
    if (!created) return;
    setBusy("eval");
    try { setEvalRes(await api.synthetic.evaluate(created.experiment_id)); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const td = evalRes?.tap_detection as Record<string, number> | undefined;
  const an = evalRes?.anomaly_detection as Record<string, number | null> | undefined;
  const dr = evalRes?.drift as Record<string, unknown> | undefined;
  const am = evalRes?.amplitude as Record<string, number> | undefined;
  const cr = evalRes?.compensation_recovery as Record<string, number> | undefined;
  return (
    <div className="space-y-5">
      <PageHeader title="Synthetic data lab" badge={<SourceTag kind="synthetic" />} description="Generate labelled synthetic tapping signals with known ground truth to test algorithms. Synthetic data never replace experimental validation." />
      <div className="grid gap-4 xl:grid-cols-[340px_1fr]">
        <Card className="h-fit"><CardHeader><CardTitle>Generator</CardTitle><CardDescription>Pulse shape, noise, drift, interference and anomalies</CardDescription></CardHeader><CardContent className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="syn-name">Name</Label><Input id="syn-name" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></div>
          <div className="space-y-1.5"><Label>Pulse template</Label><Select value={p.template} onValueChange={(v) => setP({ ...p, template: v })}><SelectTrigger aria-label="Template"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="__parametric__">Parametric press/release pulse</SelectItem>{real.map((e) => <SelectItem key={e.id} value={e.id}>Measured shape: {e.name}</SelectItem>)}</SelectContent></Select></div>
          <div className="grid grid-cols-2 gap-3">
            <NumberField label="Number of taps" value={p.n_taps} onChange={num("n_taps")} step={100} />
            <NumberField label="Tap rate" unit="Hz" value={p.tap_rate_hz} onChange={num("tap_rate_hz")} />
            <NumberField label="Sampling interval" unit="ms" value={p.sampling_ms} onChange={num("sampling_ms")} />
            <NumberField label="Pulse amplitude" unit="V" value={p.pulse_amplitude_v} onChange={num("pulse_amplitude_v")} step={0.05} />
            <NumberField label="Noise σ" unit="V" value={p.noise_std_v} onChange={num("noise_std_v")} step={0.005} />
            <NumberField label="Drift" unit="%" value={p.drift_pct} onChange={num("drift_pct")} step={1} />
            <NumberField label="Drift τ" unit="s" value={p.drift_tau_s} onChange={num("drift_tau_s")} step={5} />
            <div className="space-y-1.5"><Label>Drift shape</Label><Select value={p.drift_type} onValueChange={(v) => setP({ ...p, drift_type: v })}><SelectTrigger aria-label="Drift shape"><SelectValue /></SelectTrigger>
              <SelectContent><SelectItem value="exponential">Exponential</SelectItem><SelectItem value="linear">Linear</SelectItem><SelectItem value="none">None</SelectItem></SelectContent></Select></div>
            <NumberField label="Interference" unit="Hz" value={p.interference_freq_hz} onChange={num("interference_freq_hz")} step={10} />
            <NumberField label="Interference amp" unit="V" value={p.interference_amp_v} onChange={num("interference_amp_v")} step={0.01} />
            <NumberField label="Gain variation" unit="%" value={p.gain_variation_pct} onChange={num("gain_variation_pct")} step={0.5} />
            <NumberField label="Anomaly probability" value={p.anomaly_probability} onChange={num("anomaly_probability")} step={0.001} />
            <NumberField label="Random seed" value={p.seed} onChange={num("seed")} step={1} />
          </div>
          <Button className="w-full" onClick={generate} disabled={!!busy}>{busy === "gen" ? <Spinner /> : <FlaskConical />}Generate synthetic dataset</Button>
        </CardContent></Card>
        <div className="min-w-0 space-y-4">
          {!created ? <Card><CardContent className="p-10 text-center text-sm text-muted-foreground">Configure and generate a dataset. It is stored as a separate experiment marked as synthetic.</CardContent></Card> : (<>
            <Alert tone="info" title="Synthetic data">{created.template}. Stored as a separate experiment and excluded from material comparison by default.</Alert>
            <Card><CardHeader className="flex-row items-center justify-between space-y-0"><div><CardTitle className="flex items-center gap-2">Generated signal <SyntheticBadge /></CardTitle><CardDescription>First 3 s with ground-truth tap times</CardDescription></div>
              <Button variant="outline" size="sm" asChild><Link href={`/experiments/${created.experiment_id}`}>Open experiment</Link></Button></CardHeader>
              <CardContent>{preview ? <Plot height={300} filename="synthetic_signal" data={[{ type: "scattergl", mode: "lines", name: "Synthetic signal", x: preview.t, y: preview.v, line: { color: "#7b61ff", width: 1 } }]}
                layout={{ xaxis: { title: { text: "Time (s)" } }, yaxis: { title: { text: "V" } }, shapes: preview.tap_times_s.map((t) => ({ type: "line" as const, x0: t, x1: t, yref: "paper" as const, y0: 0, y1: 0.05, line: { color: "#00b894", width: 2 } })) }} /> : <Spinner />}</CardContent></Card>
            <Card><CardHeader className="flex-row items-center justify-between space-y-0"><div><CardTitle>Validate algorithms against ground truth</CardTitle><CardDescription>Runs tap detection, anomaly detection and drift analysis on the synthetic dataset and scores them against its known answers.</CardDescription></div>
              <Button onClick={evaluate} disabled={!!busy}>{busy === "eval" ? <Spinner /> : <Play />}Evaluate</Button></CardHeader>
              {evalRes && <CardContent className="grid gap-4 md:grid-cols-3">
                <div><p className="mb-2 text-sm font-semibold">Tap detection</p><KV cols={1} items={[["Precision", fmt(td?.precision, 4)], ["Recall", fmt(td?.recall, 4)], ["F1", fmt(td?.f1, 4)], ["Timing error", fmt(td?.median_abs_timing_error_ms, 3, "ms")]]} /></div>
                <div><p className="mb-2 text-sm font-semibold">Spike detection</p><KV cols={1} items={[["Injected spikes", String(an?.injected_spikes ?? "–")], ["Flagged taps", String(an?.flagged_taps ?? "–")], ["Spike recall", fmt(an?.spike_recall as number, 3)], ["Flag precision", fmt(an?.flag_precision as number, 3)]]} /></div>
                <div><p className="mb-2 text-sm font-semibold">Drift</p><KV cols={1} items={[["True drift", `${dr?.true_drift_pct}%`], ["Estimated (window)", `${fmt(dr?.estimated_window_change_pct as number, 3)}%`], ["Selected model", String(dr?.selected_model)]]} />
                  <p className="mt-2 text-[11px] text-muted-foreground">{String(dr?.note || "")}</p></div>
                {am && <div><p className="mb-2 text-sm font-semibold">Amplitude accuracy</p><KV cols={1} items={[["Median bias", `${fmt(am.median_bias_pct, 2)}%`], ["Per-tap correlation with truth", fmt(am.per_tap_correlation, 2)], ["Matched taps", String(am.matched_taps)]]} /></div>}
                {cr && <div className="md:col-span-2"><p className="mb-2 text-sm font-semibold">Compensation recovery (residual drift after each method)</p><KV items={Object.entries(cr).map(([k, v]) => [k.replace(/_/g, " "), `${fmt(v, 2)}%`] as [string, string])} />
                  <p className="mt-2 text-[11px] text-muted-foreground">Synthetic drift here is a pure sensor-gain change, so every method looks good. A causal method would remove a genuine force change just as completely; see the validation report.</p></div>}
              </CardContent>}</Card>
          </>)}
        </div>
      </div>
    </div>
  );
}
