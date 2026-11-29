"use client";
import Link from "next/link";
import { BarChart3, Upload } from "lucide-react";
import { Plot } from "@/components/charts/plot";
import { CompositionDot, EmptyState, ErrorState, LoadingBlock, PageHeader, Readouts, StatCard, SyntheticBadge } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { TraceThumb } from "@/features/recording/recording-bar";
import { useApi } from "@/hooks/use-api";
import { colorFor, compositionLabel, fmt, pct, displayName } from "@/lib/utils";
import { api } from "@/services/api";

const stabilityVariant = (l?: string | null) =>
  l === "stable" ? "success" : l === "settling" || l === "decreasing" || l === "conditioning" ? "warning" : l === "not measurable" ? "secondary" : l ? "destructive" : "secondary";

const compensationText = (v: boolean | null | undefined, analysed: boolean) =>
  !analysed ? "–" : v === true ? "model validated" : v === false ? "not validated" : "not testable";

export default function OverviewPage() {
  const { data, error, loading, reload } = useApi(() => api.overview(), []);
  if (loading) return <><PageHeader title="Overview" /><LoadingBlock rows={4} /></>;
  if (error) return <><PageHeader title="Overview" /><ErrorState message={error} onRetry={reload} /></>;
  if (!data) return null;
  const rows = [...data.experiments].sort((a, b) => Number(a.is_synthetic) - Number(b.is_synthetic) || (a.composition_wt_pct ?? 99) - (b.composition_wt_pct ?? 99));
  const real = rows.filter((e) => !e.is_synthetic && e.n_taps);
  const labels = real.map((e) => compositionLabel(e.composition_wt_pct));
  const colors = real.map((e, i) => colorFor(e.composition_wt_pct, i));
  // noise-dominated recordings are drawn hatched: their amplitude mostly measures noise
  const pattern = { shape: real.map((e) => (e.noise_dominated ? "/" : "")), fgcolor: "rgba(255,255,255,0.75)", size: 6 };
  const lastAnalysed = real.map((e) => e.analysed_at).filter(Boolean).sort().at(-1);
  const description = data.totals.experiments === 0 ? "Upload a tapping recording to start." :
    `${data.totals.recordings} measured recording${data.totals.recordings === 1 ? "" : "s"} and ${data.totals.detected_taps.toLocaleString()} analysed taps. Each row is one film on the tapping rig; open it to see how its numbers were measured.`;
  return (
    <div className="space-y-6">
      <PageHeader title="Overview" description={description}
        actions={<><Button variant="outline" asChild><Link href="/upload"><Upload />Upload recording</Link></Button>
          <Button asChild><Link href="/comparison"><BarChart3 />Compare films</Link></Button></>} />
      {data.totals.experiments === 0 ? (
        <EmptyState title="No recordings yet" description="Upload an oscilloscope export (CSV, TXT or XLSX) from the tapping rig. The platform inspects it, finds the taps and measures drift."
          action={<Button asChild><Link href="/upload"><Upload />Upload a recording</Link></Button>} />
      ) : (
        <>
          <Readouts>
            <StatCard label="Measured recordings" value={data.totals.recordings} hint={`${data.totals.experiments} experiment${data.totals.experiments === 1 ? "" : "s"}`} />
            <StatCard label="Taps analysed" value={data.totals.detected_taps.toLocaleString()} hint="measured recordings only" />
            <StatCard label="Synthetic sets" value={data.totals.synthetic_experiments} hint={data.totals.synthetic_taps ? `${data.totals.synthetic_taps.toLocaleString()} taps, kept apart from measurements` : "kept apart from measurements"} />
            <StatCard label="Last analysed" value={lastAnalysed ? new Date(lastAnalysed).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "–"}
              hint={lastAnalysed ? new Date(lastAnalysed).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "no analysis yet"} />
          </Readouts>

          <Card>
            <CardHeader><CardTitle>Films</CardTitle>
              <CardDescription>Two seconds of each processed recording, with the measurements that decide how far it can be trusted.</CardDescription></CardHeader>
            <CardContent className="px-2 pb-2">
              <Table label="Films">
                <THead><TR><TH>Film</TH><TH className="hidden md:table-cell">Signal, 20 to 22 s</TH><TH className="text-right">Taps</TH><TH className="text-right">Median Vpp</TH>
                  <TH className="text-right">Signal / noise floor</TH><TH className="text-right">Drift, first vs last 50 s</TH><TH>Stability</TH><TH>Compensation</TH></TR></THead>
                <TBody>{rows.map((e, i) => (
                  <TR key={e.id}>
                    <TD className="min-w-[200px]"><span className="flex items-center gap-2.5"><CompositionDot c={e.composition_wt_pct} i={i} />
                      <span className="min-w-0"><Link className="font-medium hover:text-primary hover:underline" href={`/experiments/${e.id}`}>{displayName(e.name)}</Link>
                        <span className="block text-xs text-muted-foreground">{e.is_synthetic ? <SyntheticBadge /> : `${compositionLabel(e.composition_wt_pct)}${e.sampling_interval_ms ? `, ${fmt(e.sampling_interval_ms, 2)} ms sampling` : ""}`}</span></span></span></TD>
                    <TD className="hidden md:table-cell">{e.dataset_id ? <TraceThumb datasetId={e.dataset_id} color={colorFor(e.composition_wt_pct, i)} className="h-8 w-[180px]" /> : "–"}</TD>
                    <TD className="text-right">{e.n_taps?.toLocaleString() ?? "–"}</TD>
                    <TD className="whitespace-nowrap text-right">{fmt(e.median_vpp_v, 3, "V")}</TD>
                    <TD className={e.noise_dominated ? "text-right font-medium text-warning" : "text-right"}>{e.vpp_to_noise_floor_ratio != null ? `${e.vpp_to_noise_floor_ratio.toFixed(1)}×` : "–"}</TD>
                    <TD className="text-right">{e.stability_label === "not measurable" ? <span className="text-muted-foreground">–</span> : pct(e.drift_pct)}</TD>
                    <TD>{e.stability_label ? <Badge variant={stabilityVariant(e.stability_label)}>{e.stability_label}</Badge> : <span className="text-xs text-muted-foreground">not analysed</span>}</TD>
                    <TD className="whitespace-nowrap text-muted-foreground">{compensationText(e.compensation_improves, !!e.compensation_result_id)}</TD>
                  </TR>))}
                </TBody>
              </Table>
            </CardContent>
          </Card>

          {real.length > 0 && (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card><CardHeader><CardTitle>Median peak-to-peak by composition</CardTitle>
                <CardDescription>Hatched bars are within twice the peak-to-peak of noise alone.</CardDescription></CardHeader>
                <CardContent><Plot height={260} filename="signal_by_composition" data={[{ type: "bar", x: labels, y: real.map((e) => e.median_vpp_v ?? null),
                  marker: { color: colors, pattern }, hovertemplate: "%{x}: %{y:.3f} V<extra></extra>" }]}
                  layout={{ yaxis: { title: { text: "Peak-to-peak (V)" }, rangemode: "tozero" }, showlegend: false }} /></CardContent></Card>
              <Card><CardHeader><CardTitle>Change over the recording</CardTitle>
                <CardDescription>First versus last 50 s of continuous capture. Recordings at the noise floor are not measurable and left out.</CardDescription></CardHeader>
                <CardContent><Plot height={260} filename="drift_by_composition" data={[{ type: "bar", x: labels,
                  y: real.map((e) => (e.stability_label === "not measurable" ? null : e.drift_pct ?? null)), marker: { color: colors },
                  hovertemplate: "%{x}: %{y:+.1f}%<extra></extra>" }]} layout={{ yaxis: { title: { text: "Change (%)" }, zeroline: true }, showlegend: false }} /></CardContent></Card>
            </div>
          )}
        </>
      )}
    </div>
  );
}
