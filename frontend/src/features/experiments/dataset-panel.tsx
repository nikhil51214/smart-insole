"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, Download, FileWarning } from "lucide-react";
import { toast } from "sonner";
import { KV } from "@/components/common/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmt } from "@/lib/utils";
import { api } from "@/services/api";
import type { AnalysisConfig, Dataset } from "@/types/api";

export function InspectionReport({ ds }: { ds: Dataset }) {
  const ins = ds.inspection;
  if (!ins) return null;
  const ch = ins.checks || {};
  return (
    <div className="space-y-4">
      <KV items={[
        ["Rows", ins.n_rows?.toLocaleString() ?? "–"],
        ["Time / value columns", `${ins.time_column ?? "?"} / ${ins.value_column ?? "?"}`],
        ["Sampling interval", ins.sampling_interval_s ? `${(ins.sampling_interval_s * 1000).toFixed(3)} ms (${ins.sampling_interval_source})` : "unknown"],
        ["Sampling frequency", fmt(ins.sampling_frequency_hz, 4, "Hz")],
        ["Captures (segments)", String(ch.n_segments ?? "–")],
        ["Duplicate timestamps", `${ch.duplicate_timestamps ?? 0} (${(((ch.duplicate_fraction as number) || 0) * 100).toFixed(1)}%)`],
        ["Missing / invalid values", String(ch.missing_or_invalid_values ?? 0)],
        ["Irregular sampling", ch.irregular_sampling ? "yes" : "no"],
        ["Potential outliers", String(ch.potential_outliers ?? 0)],
        ["Force reference", ins.has_force_reference ? "yes" : "no"],
      ]} />
      {ins.warnings?.length > 0 && <Alert tone="warning" title={`${ins.warnings.length} things to know about this file`}><ul className="list-disc space-y-1 pl-4">{ins.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></Alert>}
      {ins.segments && ins.segments.length > 0 && (
        <div><p className="mb-2 text-xs font-medium text-muted-foreground">Captures in file</p>
          <Table label="Captures in file"><THead><TR><TH>#</TH><TH className="text-right">Samples</TH><TH className="text-right">Time in file</TH><TH className="text-right">Duration</TH><TH className="text-right">Duplicate stamps</TH></TR></THead>
            <TBody>{ins.segments.map((s) => <TR key={s.index}><TD>{s.index}</TD><TD className="text-right">{s.n_samples.toLocaleString()}</TD>
              <TD className="text-right">{s.t_start.toFixed(1)} → {s.t_end.toFixed(1)} s</TD><TD className="text-right">{fmt(s.duration_s, 4, "s")}</TD><TD className="text-right">{s.duplicate_timestamps.toLocaleString()}</TD></TR>)}</TBody></Table></div>)}
      {ins.outliers && ins.outliers.length > 0 && (
        <div><p className="mb-2 text-xs font-medium text-muted-foreground">Largest outlier samples</p>
          <div className="flex flex-wrap gap-1.5">{ins.outliers.slice(0, 8).map((o) => <Badge key={o.row} variant="outline" className="tabular">row {o.row}: {o.value.toFixed(3)} V (z={o.robust_z})</Badge>)}</div></div>)}
    </div>
  );
}

export function ColumnMappingForm({ ds, onSaved }: { ds: Dataset; onSaved: (d: Dataset) => void }) {
  const [cols, setCols] = useState<string[]>([]);
  const [rows, setRows] = useState<(number | null)[][]>([]);
  const [time, setTime] = useState(ds.column_mapping?.time_column ?? ds.inspection?.time_column ?? "");
  const [value, setValue] = useState(ds.column_mapping?.value_column ?? ds.inspection?.value_column ?? "");
  const [force, setForce] = useState(ds.column_mapping?.force_column ?? "__none__");
  const [dtMs, setDtMs] = useState(ds.column_mapping?.sampling_interval_s ? String(ds.column_mapping.sampling_interval_s * 1000) : ds.inspection?.sampling_interval_s ? String(ds.inspection.sampling_interval_s * 1000) : "");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.datasets.preview(ds.id).then((p) => { setCols(p.columns); setRows(p.rows.slice(0, 6)); }).catch(() => {}); }, [ds.id]);
  const save = async () => {
    if (!time || !value) { toast.error("Select both a time column and a value column."); return; }
    if (time === value) { toast.error("Time and value columns must differ."); return; }
    if (dtMs && !(Number(dtMs) > 0)) { toast.error("Sampling interval must be positive."); return; }
    setBusy(true);
    try {
      const d = await api.datasets.setMapping(ds.id, { time_column: time, value_column: value, force_column: force === "__none__" ? null : force,
        sampling_interval_s: dtMs ? Number(dtMs) / 1000 : null });
      toast.success("Column mapping saved"); onSaved(d);
    } catch (e) { toast.error("Mapping rejected", { description: (e as Error).message }); } finally { setBusy(false); }
  };
  const sel = (label: string, v: string, set: (s: string) => void, allowNone = false) => (
    <div className="space-y-1.5"><Label>{label}</Label>
      <Select value={v} onValueChange={set}><SelectTrigger aria-label={label}><SelectValue placeholder="Select column" /></SelectTrigger>
        <SelectContent>{allowNone && <SelectItem value="__none__">None</SelectItem>}{cols.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}</SelectContent></Select></div>
  );
  return (
    <div className="space-y-4">
      {rows.length > 0 && <div className="overflow-x-auto rounded-md border"><Table label="Column mapping preview"><THead><TR>{cols.map((c) => <TH key={c}>{c}</TH>)}</TR></THead>
        <TBody>{rows.map((r, i) => <TR key={i}>{r.map((x, j) => <TD key={j} className="tabular">{x ?? "—"}</TD>)}</TR>)}</TBody></Table></div>}
      <div className="grid gap-3 sm:grid-cols-4">
        {sel("Time column", time, setTime)}{sel("Voltage / sensor column", value, setValue)}{sel("Force reference (optional)", force, setForce, true)}
        <div className="space-y-1.5"><Label htmlFor="map-dt">Sampling interval (ms)</Label><Input id="map-dt" value={dtMs} onChange={(e) => setDtMs(e.target.value)} placeholder="from file" /></div>
      </div>
      <div className="flex justify-end"><Button onClick={save} disabled={busy}>{busy ? "Saving…" : "Confirm mapping"}</Button></div>
    </div>
  );
}

export function AnalysisConfigForm({ ds, onSaved }: { ds: Dataset; onSaved: (d: Dataset) => void }) {
  const cfg = ds.analysis_config || { segment_mode: "first", segment_index: 0, window_start_s: null, window_end_s: null };
  const [mode, setMode] = useState<AnalysisConfig["segment_mode"]>(cfg.segment_mode);
  const [idx, setIdx] = useState(String(cfg.segment_index ?? 0));
  const [start, setStart] = useState(cfg.window_start_s != null ? String(cfg.window_start_s) : "");
  const [end, setEnd] = useState(cfg.window_end_s != null ? String(cfg.window_end_s) : "");
  const nSeg = ds.inspection?.segments?.length ?? 1;
  const save = async () => {
    try {
      const d = await api.datasets.setConfig(ds.id, { segment_mode: mode, segment_index: Number(idx) || 0,
        window_start_s: start === "" ? null : Number(start), window_end_s: end === "" ? null : Number(end) });
      toast.success("Analysis window saved. Re-run the analysis to update results."); onSaved(d);
    } catch (e) { toast.error("Invalid analysis window", { description: (e as Error).message }); }
  };
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="space-y-1.5"><Label>Captures used</Label>
          <Select value={mode} onValueChange={(v) => setMode(v as AnalysisConfig["segment_mode"])}><SelectTrigger aria-label="Captures used"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="first">First capture only</SelectItem><SelectItem value="single">A single chosen capture</SelectItem>
              <SelectItem value="concatenate" disabled={nSeg < 2}>Concatenate all captures</SelectItem></SelectContent></Select></div>
        <div className="space-y-1.5"><Label htmlFor="cfg-idx">Capture index</Label><Input id="cfg-idx" disabled={mode !== "single"} value={idx} onChange={(e) => setIdx(e.target.value)} /></div>
        <div className="space-y-1.5"><Label htmlFor="cfg-start">Window start (s)</Label><Input id="cfg-start" value={start} onChange={(e) => setStart(e.target.value)} placeholder="0" /></div>
        <div className="space-y-1.5"><Label htmlFor="cfg-end">Window end (s)</Label><Input id="cfg-end" value={end} onChange={(e) => setEnd(e.target.value)} placeholder="end of data" /></div>
      </div>
      {mode === "concatenate" && <Alert tone="warning">Concatenated captures are joined end to end. Drift is analysed only within the first continuous capture; the join is marked on every plot.</Alert>}
      <div className="flex justify-end"><Button variant="outline" onClick={save}>Save analysis window</Button></div>
    </div>
  );
}

export function DatasetCard({ ds, onChange }: { ds: Dataset; onChange: (d: Dataset) => void }) {
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
        <div><CardTitle className="flex items-center gap-2">{ds.status === "ready" ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <FileWarning className="h-4 w-4 text-amber-600" />}{ds.original_filename}</CardTitle>
          <CardDescription>{ds.file_format.toUpperCase()}, {(ds.file_size / 1e6).toFixed(2)} MB, uploaded {new Date(ds.created_at).toLocaleString()}. <span title={ds.sha256}>SHA-256 {ds.sha256.slice(0, 12)}…</span></CardDescription></div>
        <Button variant="outline" size="sm" asChild><a href={api.datasets.downloadUrl(ds.id)}><Download />Original</a></Button>
      </CardHeader>
      <CardContent className="space-y-6">
        <section><h3 className="mb-3 text-sm font-semibold">Data quality inspection</h3><InspectionReport ds={ds} /></section>
        <section><h3 className="mb-1 text-sm font-semibold">Column mapping</h3>
          <p className="mb-3 text-xs text-muted-foreground">{ds.status === "needs_mapping" ? "Automatic detection was uncertain. Please confirm which columns hold time and voltage." : "Detected automatically. Change it here if needed."}</p>
          <ColumnMappingForm ds={ds} onSaved={onChange} /></section>
        {ds.status === "ready" && <section><h3 className="mb-3 text-sm font-semibold">Analysis window</h3><AnalysisConfigForm ds={ds} onSaved={onChange} /></section>}
      </CardContent>
    </Card>
  );
}
