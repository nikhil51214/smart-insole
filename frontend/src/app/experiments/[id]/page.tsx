"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Activity, AudioWaveform, Pencil, ShieldAlert, TrendingDown } from "lucide-react";
import { ErrorState, KV, LoadingBlock, PageHeader, SyntheticBadge } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/misc";
import { AnalysisRunner } from "@/features/experiments/analysis-runner";
import { DatasetCard } from "@/features/experiments/dataset-panel";
import { ExperimentFormDialog } from "@/features/experiments/experiment-form";
import { UploadDropzone } from "@/features/experiments/upload-dropzone";
import { useApi } from "@/hooks/use-api";
import { compositionLabel, fmt, pct, displayName } from "@/lib/utils";
import { api } from "@/services/api";

export default function ExperimentDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: exp, error, loading, reload } = useApi(() => api.experiments.get(id), [id]);
  if (loading && !exp) return <LoadingBlock rows={3} />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!exp) return null;
  const ready = exp.datasets.some((d) => d.status === "ready");
  const L = exp.latest;
  return (
    <div className="space-y-6">
      <PageHeader title={displayName(exp.name)} badge={exp.is_synthetic ? <SyntheticBadge /> : <Badge variant="outline">{compositionLabel(exp.composition_wt_pct)}</Badge>}
        description={exp.notes || undefined}
        actions={<><ExperimentFormDialog experiment={exp} onSaved={() => reload()} trigger={<Button variant="outline"><Pencil />Edit</Button>} />
          <AnalysisRunner experimentId={exp.id} disabled={!ready} onDone={reload} label={L?.feature_set_id ? "Re-run analysis" : "Run analysis"} /></>} />
      {exp.is_synthetic && <Alert tone="info" title="Synthetic dataset">Generated data for software testing and algorithm validation. Not an experimental measurement.</Alert>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card><CardHeader><CardTitle>Film and set-up</CardTitle></CardHeader><CardContent>
          <KV items={[["Composition", compositionLabel(exp.composition_wt_pct)], ["Sensor ID", exp.sensor_id || "–"],
            ["Sampling interval", exp.sampling_interval_s ? `${(exp.sampling_interval_s * 1000).toFixed(2)} ms` : "–"], ["Duration", fmt(exp.duration_s, 4, "s")],
            ["Created", new Date(exp.created_at).toLocaleDateString()]]} cols={1} />
          {exp.material_notes && <p className="mt-3 text-sm text-muted-foreground">{exp.material_notes}</p>}
        </CardContent></Card>
        <Card className="lg:col-span-2"><CardHeader><CardTitle>Latest analysis</CardTitle></CardHeader><CardContent>
          {!L?.feature_set_id ? <p className="text-sm text-muted-foreground">{ready ? "No analysis yet. Run the analysis to detect taps, anomalies and drift." : "Upload a dataset and confirm its column mapping first."}</p> : (
            <div className="space-y-4">
              <KV items={[["Detected taps", `${L.n_taps?.toLocaleString()} (${L.detection_mode} mode, ${L.detection_ratio ? (L.detection_ratio * 100).toFixed(0) : "–"}% of expected)`],
                ["Median peak-to-peak", fmt(L.median_vpp_v, 3, "V")], ["Median tap SNR", fmt(L.median_tap_snr_db, 3, "dB")],
                ["Spectral SNR (raw)", fmt(L.spectral_snr_db, 3, "dB")], ["Robust anomaly rate", L.robust_anomaly_rate != null ? `${(L.robust_anomaly_rate * 100).toFixed(1)}%` : "–"],
                ["Signal / noise floor", L.vpp_to_noise_floor_ratio != null ? `${L.vpp_to_noise_floor_ratio.toFixed(1)}×${L.noise_dominated ? " (noise-dominated)" : ""}` : "–"],
                ["Drift (first vs last 50 s)", L.stability_label === "not measurable" ? "not measurable" : pct(L.drift_pct)], ["Stability", L.stability_label ?? "–"],
                ["Compensation", L.compensation_improves === true ? "model validated on held-out data" : L.compensation_improves === false ? "not validated" : "not testable"]]} />
              <div className="flex flex-wrap gap-2">
                {[["/signal", "Open signal", AudioWaveform], ["/taps", "Open taps", Activity], ["/anomaly", "Open anomalies", ShieldAlert], ["/drift", "Open drift", TrendingDown]].map(([h, l, I]) => {
                  const Icon = I as React.ElementType;
                  return <Button key={h as string} size="sm" variant="outline" asChild><Link href={`${h}?exp=${exp.id}`}><Icon />{l as string}</Link></Button>;
                })}
              </div>
            </div>)}
        </CardContent></Card>
      </div>
      {exp.datasets.length === 0 ? (
        <Card><CardHeader><CardTitle>Upload a recording</CardTitle></CardHeader><CardContent><UploadDropzone experimentId={exp.id} onUploaded={() => reload()} /></CardContent></Card>
      ) : exp.datasets.map((d) => <DatasetCard key={d.id} ds={d} onChange={() => reload()} />)}
    </div>
  );
}
