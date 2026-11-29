"use client";
import { useRef, useState } from "react";
import { ArrowRight, Footprints, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, PageHeader, SourceTag, Spinner } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Alert } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { api } from "@/services/api";

const STAGES = [
  { title: "Sensors", items: ["Heel", "Metatarsal", "Toe", "Left + right foot"] },
  { title: "Reference", items: ["IMU", "Force plate", "Synchronised video"] },
  { title: "Processing", items: ["Mains notch", "Drift compensation", "Event candidates"] },
  { title: "Models", items: ["1D CNN", "TCN", "BiLSTM"] },
  { title: "Outputs", items: ["Heel strike / toe off", "Cadence, stance, swing", "Symmetry, variability", "Abnormal pattern flag"] },
];

export default function GaitPage() {
  const schema = useApi(() => api.gait.schema(), []);
  const list = useApi(() => api.gait.list(), []);
  const ref = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const upload = async (f: File) => {
    if (!name.trim()) { toast.error("Enter a dataset name first."); return; }
    setBusy(true);
    try { const g = await api.gait.upload(f, name.trim()); toast[g.validation.ready_for_model_development ? "success" : "warning"](g.validation.status); setName(""); list.reload(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const s = schema.data as Record<string, unknown> | null;
  return (
    <div className="space-y-5">
      <PageHeader title="Gait monitoring" badge={<SourceTag kind="future" />} description="Future extension: the architecture and data-ingestion interface for human-walking datasets." />
      <Alert tone="warning" title="Requires new human-walking datasets">The current recordings are tapping data from a test rig. No gait model has been trained and no gait accuracy is reported. Models will be developed only after walking data with independent reference labels (IMU, force plate or synchronised video) have been collected and validated.</Alert>
      <Card><CardHeader><CardTitle>Planned architecture</CardTitle></CardHeader><CardContent>
        <div className="flex flex-col gap-3 lg:flex-row lg:items-stretch">{STAGES.map((st, i) => (
          <div key={st.title} className="flex flex-1 items-stretch gap-3"><div className="flex-1 rounded-xl border bg-muted/30 p-4"><p className="text-xs font-semibold uppercase tracking-wide text-primary">{st.title}</p>
            <ul className="mt-2 space-y-1 text-sm">{st.items.map((x) => <li key={x}>{x}</li>)}</ul></div>{i < STAGES.length - 1 && <ArrowRight className="hidden h-4 w-4 shrink-0 self-center text-muted-foreground lg:block" />}</div>))}</div>
      </CardContent></Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardHeader><CardTitle>Dataset schema</CardTitle><CardDescription>{String(s?.description ?? "")}</CardDescription></CardHeader><CardContent className="space-y-3 text-sm">
          {s ? <>
            <p className="font-medium">Sensor channels</p><div className="flex flex-wrap gap-1.5">{Object.keys((s.sensor_channels as object) || {}).map((c) => <Badge key={c} variant="outline" className="font-mono">{c}</Badge>)}</div>
            <p className="font-medium">Optional reference columns</p><ul className="space-y-1 text-muted-foreground">{Object.entries((s.optional_reference as Record<string, string>) || {}).map(([k, v]) => <li key={k}><span className="font-mono text-foreground">{k}</span>: {v}</li>)}</ul>
            <p className="font-medium">Planned models</p><ul className="list-inside list-disc text-muted-foreground">{((s.planned_models as string[]) || []).map((m) => <li key={m}>{m}</li>)}</ul>
            <p className="font-medium">Validation protocol</p><p className="text-muted-foreground">{String(s.validation_protocol)}</p>
            <p className="text-xs text-muted-foreground">Minimum sampling rate: {String(s.minimum_sampling_hz)} Hz</p></> : <Spinner />}
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Ingest a walking dataset</CardTitle><CardDescription>The file is stored and checked against the schema. Nothing is trained automatically.</CardDescription></CardHeader>
          <CardContent className="space-y-3">
            <Input aria-label="Dataset name" placeholder="e.g. Subject 01, overground walking" value={name} onChange={(e) => setName(e.target.value)} />
            <input ref={ref} type="file" accept=".csv,.txt,.xlsx" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
            <Button onClick={() => ref.current?.click()} disabled={busy}>{busy ? <Spinner /> : <Upload />}Choose file</Button>
            {list.data?.length ? <Table label="Gait recordings"><THead><TR><TH>Name</TH><TH>Channels</TH><TH>Hz</TH><TH>Status</TH><TH><span className="sr-only">Actions</span></TH></TR></THead><TBody>{list.data.map((g) => (
              <TR key={g.id}><TD><p className="font-medium">{g.name}</p><p className="text-[11px] text-muted-foreground">{g.original_filename}</p></TD>
                <TD className="text-xs">{g.validation.sensor_channels.join(", ") || "none"}</TD><TD>{g.validation.sampling_hz?.toFixed(0) ?? "–"}</TD>
                <TD>{g.validation.ready_for_model_development ? <Badge variant="success">ready</Badge> : <Badge variant="warning" title={g.validation.issues.join(" ")}>incomplete</Badge>}
                  {g.validation.issues.length > 0 && <p className="mt-1 max-w-xs text-[11px] text-muted-foreground">{g.validation.issues[0]}</p>}</TD>
                <TD><ConfirmDialog title="Delete gait dataset?" description={g.name} onConfirm={async () => { await api.gait.remove(g.id); list.reload(); }}
                  trigger={<Button variant="ghost" size="icon" aria-label="Delete"><Trash2 className="text-muted-foreground" /></Button>} /></TD></TR>))}</TBody></Table>
              : <EmptyState title="No walking datasets yet" description="Upload multi-channel insole recordings with reference labels." />}
          </CardContent></Card>
      </div>
      <p className="flex items-center gap-2 text-xs text-muted-foreground"><Footprints className="h-3.5 w-3.5" />Gait metrics will be reported only after leave-one-subject-out validation against reference events.</p>
    </div>
  );
}
