"use client";
import { useEffect, useState } from "react";
import { Download, FileText, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { CompositionDot, EmptyState, PageHeader, Spinner, SyntheticBadge } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { displayName } from "@/lib/utils";
import { api } from "@/services/api";

const SECTIONS: [string, string][] = [["experiment", "Experiment information"], ["data_quality", "Data quality summary"], ["signal", "Signal characteristics"], ["taps", "Tap features"],
  ["anomaly", "Anomaly analysis"], ["drift", "Drift analysis"], ["compensation", "Compensation results"], ["comparison", "Material comparison"], ["limitations", "Scientific limitations"], ["conclusions", "Conclusions"]];

export default function ReportsPage() {
  const exps = useApi(() => api.experiments.list(), []);
  const reports = useApi(() => api.reports.list(), []);
  const [ids, setIds] = useState<string[]>([]);
  const [sections, setSections] = useState<string[]>(SECTIONS.map(([k]) => k));
  const [title, setTitle] = useState("Smart Insole Sensor Characterisation Report");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (exps.data && !ids.length) setIds(exps.data.filter((e) => !e.is_synthetic && e.latest?.feature_set_id).map((e) => e.id)); }, [exps.data, ids.length]);
  const pending = (reports.data || []).some((r) => r.status === "queued" || r.status === "running");
  useEffect(() => { if (!pending) return; const t = setInterval(() => reports.reload(), 1500); return () => clearInterval(t); }, [pending, reports]);
  const create = async () => {
    if (!ids.length) return toast.error("Select at least one experiment.");
    if (!sections.length) return toast.error("Select at least one section.");
    setBusy(true);
    try { await api.reports.create({ title, experiment_ids: ids, sections }); toast.success("Report generation started"); reports.reload(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-5">
      <PageHeader title="Reports" description="Generate PDF reports with figures, tables, limitations and conclusions computed from stored results." />
      <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
        <Card><CardHeader><CardTitle>New report</CardTitle></CardHeader><CardContent className="space-y-4">
          <div className="space-y-1.5"><Label htmlFor="rep-title">Title</Label><Input id="rep-title" value={title} onChange={(e) => setTitle(e.target.value)} /></div>
          <div><p className="mb-2 text-xs font-medium text-muted-foreground">Experiments</p><div className="space-y-1.5">{(exps.data || []).map((e, i) => (
            <label key={e.id} className="flex items-center gap-2 text-sm"><Checkbox aria-label={e.name} checked={ids.includes(e.id)} onCheckedChange={(c) => setIds((s) => (c ? [...s, e.id] : s.filter((x) => x !== e.id)))} />
              <CompositionDot c={e.composition_wt_pct} i={i} />{displayName(e.name)}{e.is_synthetic && <SyntheticBadge />}{!e.latest?.feature_set_id && <span className="text-xs text-muted-foreground">(not analysed)</span>}</label>))}</div></div>
          <div><p className="mb-2 text-xs font-medium text-muted-foreground">Sections</p><div className="grid grid-cols-2 gap-1.5">{SECTIONS.map(([k, l]) => (
            <label key={k} className="flex items-center gap-2 text-sm"><Checkbox aria-label={l} checked={sections.includes(k)} onCheckedChange={(c) => setSections((s) => (c ? [...s, k] : s.filter((x) => x !== k)))} />{l}</label>))}</div></div>
          <Button onClick={create} disabled={busy || exps.loading}>{busy ? <Spinner /> : <FileText />}Generate PDF</Button>
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Generated reports</CardTitle><CardDescription>Stored on the server; available after restarts</CardDescription></CardHeader><CardContent className="px-2">
          {!reports.data?.length ? <EmptyState title="No reports yet" /> : <Table label="Generated reports"><THead><TR><TH>Report</TH><TH>Status</TH><TH><span className="sr-only">Actions</span></TH></TR></THead><TBody>{reports.data.map((r) => (
            <TR key={r.id}><TD><p className="font-medium">{r.title}</p><p className="text-[11px] text-muted-foreground">{new Date(r.created_at).toLocaleString()}, {r.experiment_ids.length} recording{r.experiment_ids.length === 1 ? "" : "s"}, {r.sections.length} sections</p>
              {r.error && <p className="text-[11px] text-destructive">{r.error}</p>}</TD>
              <TD>{r.status === "done" ? <Badge variant="success">ready</Badge> : r.status === "failed" ? <Badge variant="destructive">failed</Badge> : <Badge><Spinner className="h-3 w-3" />{r.status}</Badge>}</TD>
              <TD className="whitespace-nowrap text-right">{r.download_ready && <Button size="sm" variant="outline" asChild><a href={api.reports.downloadUrl(r.id)}><Download />PDF</a></Button>}
                <ConfirmDialog title="Delete report?" description={r.title} onConfirm={async () => { await api.reports.remove(r.id); reports.reload(); }}
                  trigger={<Button variant="ghost" size="icon" aria-label="Delete report"><Trash2 className="text-muted-foreground" /></Button>} /></TD></TR>))}</TBody></Table>}
        </CardContent></Card>
      </div>
    </div>
  );
}
