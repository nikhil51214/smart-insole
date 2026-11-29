"use client";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api } from "@/services/api";
import type { Experiment } from "@/types/api";

export const COMPOSITIONS = ["0", "5", "10", "15", "20", "25", "30"];

export interface ExperimentFields { name: string; composition: string; sensor_id: string; sampling_ms: string; duration_s: string; material_notes: string; notes: string }
export const emptyFields = (e?: Experiment | null): ExperimentFields => ({
  name: e?.name ?? "", composition: e?.composition_wt_pct != null ? String(e.composition_wt_pct) : "", sensor_id: e?.sensor_id ?? "",
  sampling_ms: e?.sampling_interval_s ? String(e.sampling_interval_s * 1000) : "", duration_s: e?.duration_s ? String(e.duration_s) : "",
  material_notes: e?.material_notes ?? "", notes: e?.notes ?? "",
});

export function validateFields(f: ExperimentFields): string | null {
  if (!f.name.trim()) return "Experiment name is required.";
  if (f.composition !== "" && (isNaN(Number(f.composition)) || Number(f.composition) < 0 || Number(f.composition) > 100)) return "Composition must be between 0 and 100 wt%.";
  if (f.sampling_ms !== "" && (isNaN(Number(f.sampling_ms)) || Number(f.sampling_ms) <= 0)) return "Sampling interval must be a positive number of milliseconds.";
  if (f.duration_s !== "" && (isNaN(Number(f.duration_s)) || Number(f.duration_s) <= 0)) return "Duration must be a positive number of seconds.";
  return null;
}

export function toPayload(f: ExperimentFields) {
  return { name: f.name.trim(), composition_wt_pct: f.composition === "" ? null : Number(f.composition), sensor_id: f.sensor_id || null,
    sampling_interval_s: f.sampling_ms === "" ? null : Number(f.sampling_ms) / 1000, duration_s: f.duration_s === "" ? null : Number(f.duration_s),
    material_notes: f.material_notes || null, notes: f.notes || null };
}

export function ExperimentFieldsForm({ value, onChange }: { value: ExperimentFields; onChange: (v: ExperimentFields) => void }) {
  const set = (k: keyof ExperimentFields) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onChange({ ...value, [k]: e.target.value });
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="exp-name">Experiment name *</Label><Input id="exp-name" value={value.name} onChange={set("name")} placeholder="e.g. PVDF + 10 wt% BaTiO3, film B" /></div>
      <div className="space-y-1.5"><Label>BaTiO₃ composition (wt%)</Label>
        <Select value={value.composition} onValueChange={(v) => onChange({ ...value, composition: v })}>
          <SelectTrigger aria-label="Composition"><SelectValue placeholder="Select composition" /></SelectTrigger>
          <SelectContent>{COMPOSITIONS.map((c) => <SelectItem key={c} value={c}>{c} wt%</SelectItem>)}</SelectContent>
        </Select></div>
      <div className="space-y-1.5"><Label htmlFor="exp-sensor">Sensor ID</Label><Input id="exp-sensor" value={value.sensor_id} onChange={set("sensor_id")} placeholder="PENG-10b" /></div>
      <div className="space-y-1.5"><Label htmlFor="exp-dt">Sampling interval (ms)</Label><Input id="exp-dt" value={value.sampling_ms} onChange={set("sampling_ms")} placeholder="auto-detect from file" inputMode="decimal" /></div>
      <div className="space-y-1.5"><Label htmlFor="exp-dur">Experimental duration (s)</Label><Input id="exp-dur" value={value.duration_s} onChange={set("duration_s")} placeholder="500" inputMode="decimal" /></div>
      <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="exp-mat">Material notes</Label><Textarea id="exp-mat" value={value.material_notes} onChange={set("material_notes")} placeholder="Film preparation, thickness, poling, electrodes…" /></div>
      <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="exp-notes">Experimental notes</Label><Textarea id="exp-notes" value={value.notes} onChange={set("notes")} placeholder="Tapping rig, force, frequency, conditions…" /></div>
    </div>
  );
}

export function ExperimentFormDialog({ trigger, experiment, onSaved }: { trigger: React.ReactNode; experiment?: Experiment; onSaved?: (e: Experiment) => void }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState<ExperimentFields>(emptyFields(experiment));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    const v = validateFields(f);
    if (v) { setErr(v); return; }
    setBusy(true);
    try {
      const e = experiment ? await api.experiments.update(experiment.id, toPayload(f)) : await api.experiments.create(toPayload(f));
      toast.success(experiment ? "Experiment updated" : "Experiment created");
      setOpen(false); onSaved?.(e);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (o) { setF(emptyFields(experiment)); setErr(null); } }}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="max-w-2xl">
        <DialogHeader><DialogTitle>{experiment ? "Edit experiment" : "New experiment"}</DialogTitle>
          <DialogDescription>Metadata is stored with every analysis and appears in reports.</DialogDescription></DialogHeader>
        <ExperimentFieldsForm value={f} onChange={setF} />
        {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
        <DialogFooter><Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button onClick={save} disabled={busy}>{busy ? "Saving…" : "Save"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
