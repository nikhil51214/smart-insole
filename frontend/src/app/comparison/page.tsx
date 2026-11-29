"use client";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useTheme } from "next-themes";
import { Plot } from "@/components/charts/plot";
import { CompositionDot, EmptyState, ErrorState, LoadingBlock, PageHeader, SourceTag, Spinner, SyntheticBadge } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Checkbox, Slider } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { colorFor, compositionLabel, fmt, pct, displayName } from "@/lib/utils";
import { api } from "@/services/api";
import type { Comparison } from "@/types/api";

const WEIGHT_LABELS: Record<string, string> = { signal_strength: "Signal strength", signal_stability: "Signal stability", low_noise: "Low noise", low_drift: "Low drift", repeatability: "Repeatability" };
const DEFAULT_W = { signal_strength: 0.3, signal_stability: 0.2, low_noise: 0.2, low_drift: 0.15, repeatability: 0.15 };
// [metric key, title, transform, error-bar keys (low, high) or null]. Bars are medians of per-tap values with the
// interquartile range as whiskers; drift uses its 95% block-bootstrap interval; repeatability is one value per recording.
const IQR = (k: string): [string, string] => [`${k}_q25`, `${k}_q75`];
const METRIC_CHARTS: [string, string, (v: number) => number, [string, string] | null][] = [
  ["median_peak_to_peak_v", "Peak-to-peak (V)", (v) => v, IQR("median_peak_to_peak_v")],
  ["median_positive_peak_v", "Positive peak (V)", (v) => v, IQR("median_positive_peak_v")],
  ["median_negative_peak_v", "Negative peak (V)", (v) => v, IQR("median_negative_peak_v")],
  ["median_energy_v2s", "Pulse energy (V²·s)", (v) => v, IQR("median_energy_v2s")],
  ["median_noise_rms_v", "Noise RMS (mV)", (v) => v * 1000, IQR("median_noise_rms_v")],
  ["median_tap_snr_db", "Tap SNR (dB)", (v) => v, IQR("median_tap_snr_db")],
  ["drift_pct", "Drift (%)", (v) => v, ["drift_pct_ci_lo", "drift_pct_ci_hi"]],
  ["repeatability_cv_pct", "Repeatability: tap-to-tap CV, phase-corrected (%)", (v) => v, null]];
const ERROR_NOTE: Record<string, string> = { drift_pct: "Whiskers: 95% block-bootstrap interval", repeatability_cv_pct: "One value per recording, no whiskers" };

function ComparisonPage() {
  const params = useSearchParams();
  const { data: exps, loading, error, reload } = useApi(() => api.experiments.list(), []);
  const analysed = useMemo(() => (exps || []).filter((e) => e.latest?.feature_set_id), [exps]);
  const [ids, setIds] = useState<string[]>([]);
  const [w, setW] = useState<Record<string, number>>(DEFAULT_W);
  const [res, setRes] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    if (!analysed.length) return;
    const fromUrl = params.get("ids")?.split(",").filter((i) => analysed.some((e) => e.id === i));
    setIds(fromUrl?.length ? fromUrl : analysed.filter((e) => !e.is_synthetic).map((e) => e.id));
  }, [analysed, params]);
  useEffect(() => {
    if (ids.length === 0) { setRes(null); return; }
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      setBusy(true); setErr(null);
      try { setRes(await api.comparison.run({ experiment_ids: ids, weights: w })); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
    }, 350);
  }, [ids, w]);

  if (loading) return <LoadingBlock />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!analysed.length) return <><PageHeader title="Material comparison" /><EmptyState title="No analysed experiments" description="Run the analysis on at least one experiment." /></>;
  const rows = res ? [...res.ranking, ...(res.unranked ?? [])].sort((a, b) => (a.composition_wt_pct ?? 0) - (b.composition_wt_pct ?? 0)) : [];
  const labels = rows.map((r) => `${compositionLabel(r.composition_wt_pct)}${r.is_synthetic ? " (syn)" : ""}`);
  const colors = rows.map((r, i) => colorFor(r.composition_wt_pct, i));
  const { resolvedTheme } = useTheme();
  const whisker = resolvedTheme === "dark" ? "#e2e8f0" : "#1e293b";
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const barTrace = (k: string, f: (v: number) => number, ek: [string, string] | null) => {
    const y = rows.map((r) => { const v = num(r.metrics[k]); return v == null ? null : f(v); });
    const lo = rows.map((r) => { const v = ek ? num(r.metrics[ek[0]]) : null; return v == null ? null : f(v); });
    const hi = rows.map((r) => { const v = ek ? num(r.metrics[ek[1]]) : null; return v == null ? null : f(v); });
    // transforms are increasing, so a transformed quartile stays on the same side of the transformed median
    const plus = y.map((v, i) => (v == null || hi[i] == null ? null : Math.max(0, hi[i]! - v)));
    const minus = y.map((v, i) => (v == null || lo[i] == null ? null : Math.max(0, v - lo[i]!)));
    const hasErr = ek != null && plus.some((v) => v != null);
    const range = hasErr ? `<br>range shown: %{customdata[0]:.4g} to %{customdata[1]:.4g}` : "";
    return { type: "bar" as const, x: labels, y, marker: { color: colors }, customdata: rows.map((_, i) => [lo[i], hi[i]]),
      hovertemplate: `%{x}: %{y:.4g}${range}<extra></extra>`,
      ...(hasErr ? { error_y: { type: "data" as const, symmetric: false, array: plus as number[], arrayminus: minus as number[], color: whisker, thickness: 1.5, width: 6 } } : {}) };
  };
  const crit = Object.keys(WEIGHT_LABELS);
  return (
    <div className="space-y-5">
      <PageHeader title="Material comparison" description="Compare compositions on measured per-tap metrics and a transparent weighted score." badge={<SourceTag kind="measured" />} />
      <div className="grid gap-4 xl:grid-cols-[300px_1fr]">
        <div className="space-y-4">
          <Card><CardHeader><CardTitle>Experiments</CardTitle></CardHeader><CardContent className="space-y-2">
            {analysed.map((e, i) => <label key={e.id} className="flex items-center gap-2 text-sm"><Checkbox checked={ids.includes(e.id)} aria-label={e.name}
              onCheckedChange={(c) => setIds((s) => (c ? [...s, e.id] : s.filter((x) => x !== e.id)))} /><CompositionDot c={e.composition_wt_pct} i={i} /><span className="flex-1 truncate">{displayName(e.name)}</span>{e.is_synthetic && <SyntheticBadge />}</label>)}
          </CardContent></Card>
          <Card><CardHeader><CardTitle>Weights</CardTitle><CardDescription>Re-normalised to sum to 1</CardDescription></CardHeader><CardContent className="space-y-4">
            {crit.map((k) => <div key={k} className="space-y-2"><div className="flex justify-between text-xs"><span>{WEIGHT_LABELS[k]}</span><span className="tabular text-muted-foreground">{w[k].toFixed(2)}</span></div>
              <Slider aria-label={WEIGHT_LABELS[k]} min={0} max={1} step={0.05} value={[w[k]]} onValueChange={([v]) => setW((x) => ({ ...x, [k]: v }))} /></div>)}
            <Button variant="ghost" size="sm" className="w-full" onClick={() => setW(DEFAULT_W)}>Reset weights</Button>
          </CardContent></Card>
        </div>
        <div className="min-w-0 space-y-4">
          {err && <ErrorState message={err} />}
          {!res ? <Spinner /> : (<>
            <Alert tone="warning" title="Scientific caution">{res.caution}</Alert>
            {(res.warnings ?? []).length > 0 && <Alert tone="info" title="Measurement caveats"><ul className="list-disc space-y-1 pl-4">{res.warnings!.map((w) => <li key={w}>{w}</li>)}</ul></Alert>}
            <Card><CardHeader className="flex-row items-center justify-between space-y-0"><div><CardTitle>Weighted ranking</CardTitle><CardDescription>{res.methodology}</CardDescription></div>{busy && <Spinner />}</CardHeader>
              <CardContent className="space-y-2">
                <div className="overflow-x-auto"><Table label="Weighted ranking"><THead><TR><TH>#</TH><TH>Experiment</TH><TH className="text-right">Score</TH>{crit.map((k) => <TH key={k} className="text-right">{WEIGHT_LABELS[k]}</TH>)}</TR></THead>
                  <TBody>{res.ranking.map((r, i) => <TR key={r.experiment_id}><TD>{r.rank}</TD><TD><span className="flex items-center gap-2"><CompositionDot c={r.composition_wt_pct} i={i} />{displayName(r.name)}</span>
                    {(r.joins_s?.length ?? 0) > 0 && <Badge variant="secondary" className="mt-1">concatenated captures</Badge>}</TD>
                    <TD className="text-right"><div className="flex items-center justify-end gap-2"><div className="h-1.5 w-16 overflow-hidden rounded-full bg-secondary"><div className="h-full bg-primary" style={{ width: `${r.score * 100}%` }} /></div><span className="font-semibold">{r.score.toFixed(2)}</span></div></TD>
                    {crit.map((k) => <TD key={k} className="text-right text-xs text-muted-foreground">{r.normalized[k] == null ? "–" : r.normalized[k]!.toFixed(2)}</TD>)}</TR>)}</TBody></Table></div>
                <p className="pt-2 text-sm font-medium">Normalised criteria profile</p>
                <div className="mx-auto max-w-2xl"><Plot height={380} filename="criteria_radar" data={res.ranking.map((r, i) => ({ type: "scatterpolar" as const, r: [...crit.map((k) => r.normalized[k] ?? 0), r.normalized[crit[0]] ?? 0],
                  theta: [...crit.map((k) => WEIGHT_LABELS[k]), WEIGHT_LABELS[crit[0]]], fill: "toself" as const, name: compositionLabel(r.composition_wt_pct), opacity: 0.55,
                  line: { color: colorFor(r.composition_wt_pct, i) } }))} layout={{ polar: { radialaxis: { range: [0, 1], tickfont: { size: 9 } }, bgcolor: "rgba(0,0,0,0)" }, margin: { l: 90, r: 90, t: 30, b: 40 }, legend: { orientation: "h", y: -0.12, x: 0.5, xanchor: "center" } }} /></div>
              </CardContent></Card>
            <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
              {METRIC_CHARTS.map(([k, label, f, ek]) => <Card key={k}><CardHeader className="pb-1"><CardTitle className="text-xs">{label}</CardTitle>
                <CardDescription className="text-[11px]">{ERROR_NOTE[k] ?? (ek ? "Bar: median of taps. Whiskers: interquartile range (25th to 75th percentile)" : "")}</CardDescription></CardHeader><CardContent>
                <Plot height={200} filename={`compare_${k}`} data={[barTrace(k, f, ek)]} layout={{ margin: { l: 48, r: 8, t: 8, b: 32 }, showlegend: false }} /></CardContent></Card>)}
            </div>
            <Card><CardHeader><CardTitle>Metric table</CardTitle></CardHeader><CardContent className="px-2">
              <Table className="whitespace-nowrap"><THead><TR><TH>Composition</TH><TH className="text-right">Taps</TH><TH className="text-right">Vpp (V)</TH><TH className="text-right">Energy</TH><TH className="text-right">Noise (mV)</TH>
                <TH className="text-right">Tap SNR</TH><TH className="text-right">Spectral SIR</TH><TH className="text-right">Drift</TH><TH className="text-right">Tap-to-tap CV (raw / phase-corr.)</TH><TH className="text-right">Vpp / noise floor</TH><TH className="text-right">Robust anomaly rate</TH><TH>Stability</TH></TR></THead>
                <TBody>{rows.map((r) => { const m = r.metrics as Record<string, number | null>; return (
                  <TR key={r.experiment_id}><TD>{compositionLabel(r.composition_wt_pct)}</TD><TD className="text-right">{m.n_taps}</TD><TD className="text-right">{fmt(m.median_peak_to_peak_v)}</TD>
                    <TD className="text-right">{fmt(m.median_energy_v2s)}</TD><TD className="text-right">{fmt((m.median_noise_rms_v ?? 0) * 1000)}</TD><TD className="text-right">{fmt(m.median_tap_snr_db)} dB</TD>
                    <TD className="text-right">{fmt(m.spectral_sir_db)} dB</TD><TD className="text-right">{pct(m.drift_pct)}</TD><TD className="text-right">{fmt(m.tap_to_tap_cv_pct)}% / {fmt(m.repeatability_cv_pct)}%</TD><TD className="text-right">{fmt(m.vpp_to_noise_floor_ratio)}×</TD>
                    <TD className="text-right">{m.anomaly_fraction != null ? `${(m.anomaly_fraction * 100).toFixed(1)}%` : "–"}</TD><TD>{String(r.metrics.stability_label ?? "–")}</TD></TR>); })}</TBody></Table>
            </CardContent></Card>
            <Card><CardHeader><CardTitle>Scoring methodology</CardTitle></CardHeader><CardContent><ul className="space-y-1.5 text-sm text-muted-foreground">
              {Object.entries(res.criteria).map(([k, c]) => <li key={k}><span className="font-medium text-foreground">{WEIGHT_LABELS[k]}</span> ({(res.weights[k] * 100).toFixed(0)}%): {c.description} {c.higher_is_better ? "Higher is better." : "Lower is better."}</li>)}
            </ul></CardContent></Card>
          </>)}
        </div>
      </div>
    </div>
  );
}
export default function Page() { return <Suspense fallback={<LoadingBlock />}><ComparisonPage /></Suspense>; }
