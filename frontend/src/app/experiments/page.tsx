"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BarChart3, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { CompositionDot, EmptyState, ErrorState, LoadingBlock, PageHeader, SyntheticBadge } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { compositionLabel, fmt, pct, displayName } from "@/lib/utils";
import { api } from "@/services/api";
import { ExperimentFormDialog } from "@/features/experiments/experiment-form";

export default function ExperimentsPage() {
  const { data, error, loading, reload } = useApi(() => api.experiments.list(), []);
  const [selected, setSelected] = useState<string[]>([]);
  const router = useRouter();
  const toggle = (id: string) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const remove = async (id: string, name: string) => {
    try { await api.experiments.remove(id); toast.success(`Deleted "${name}"`); setSelected((s) => s.filter((x) => x !== id)); reload(); }
    catch (e) { toast.error("Delete failed", { description: (e as Error).message }); }
  };
  return (
    <div>
      <PageHeader title="Experiments" description="All recordings with their metadata and latest analysis results. Select several to compare them."
        actions={<>
          <Button variant="outline" disabled={selected.length < 2} onClick={() => router.push(`/comparison?ids=${selected.join(",")}`)}><BarChart3 />Compare selected ({selected.length})</Button>
          <ExperimentFormDialog onSaved={(e) => router.push(`/experiments/${e.id}`)} trigger={<Button><Plus />New experiment</Button>} />
        </>} />
      {loading ? <LoadingBlock /> : error ? <ErrorState message={error} onRetry={reload} /> : !data?.length ? (
        <EmptyState title="No experiments" description="Create an experiment and upload a recording." action={<Button asChild><Link href="/upload">Upload data</Link></Button>} />
      ) : (
        <Card className="px-2 py-1">
          <Table label="Experiments">
            <THead><TR><TH className="w-8"><span className="sr-only">Select</span></TH><TH>Name</TH><TH>Composition</TH><TH>Sensor</TH><TH className="text-right">Sampling</TH><TH className="text-right">Taps</TH>
              <TH className="text-right">Median Vpp</TH><TH className="text-right">Drift</TH><TH>Status</TH><TH className="w-10"><span className="sr-only">Actions</span></TH></TR></THead>
            <TBody>
              {data.map((e, i) => {
                const ds = e.datasets.at(-1);
                return (
                  <TR key={e.id}>
                    <TD><Checkbox aria-label={`Select ${e.name}`} checked={selected.includes(e.id)} onCheckedChange={() => toggle(e.id)} /></TD>
                    <TD><Link href={`/experiments/${e.id}`} className="font-medium hover:underline">{displayName(e.name)}</Link> {e.is_synthetic && <SyntheticBadge />}
                      <p className="text-[11px] text-muted-foreground">{new Date(e.created_at).toLocaleString()}</p></TD>
                    <TD><span className="flex items-center gap-2"><CompositionDot c={e.composition_wt_pct} i={i} />{compositionLabel(e.composition_wt_pct)}</span></TD>
                    <TD className="text-muted-foreground">{e.sensor_id || "–"}</TD>
                    <TD className="text-right">{e.sampling_interval_s ? `${(e.sampling_interval_s * 1000).toFixed(0)} ms` : "–"}</TD>
                    <TD className="text-right">{e.latest?.n_taps?.toLocaleString() ?? "–"}</TD>
                    <TD className="text-right">{fmt(e.latest?.median_vpp_v, 3, "V")}</TD>
                    <TD className="text-right">{pct(e.latest?.drift_pct)}</TD>
                    <TD>{!ds ? <Badge variant="secondary">no data</Badge> : ds.status !== "ready" ? <Badge variant="warning">{ds.status.replace("_", " ")}</Badge>
                      : e.latest?.feature_set_id ? <Badge variant="success">analysed</Badge> : <Badge>ready</Badge>}</TD>
                    <TD><ConfirmDialog title={`Delete "${e.name}"?`} description="The experiment, its uploaded files and all analysis results will be permanently deleted."
                      onConfirm={() => remove(e.id, e.name)} trigger={<Button variant="ghost" size="icon" aria-label={`Delete ${e.name}`}><Trash2 className="text-muted-foreground" /></Button>} /></TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        </Card>
      )}
    </div>
  );
}
