"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/common/page";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { AnalysisRunner } from "@/features/experiments/analysis-runner";
import { DatasetCard } from "@/features/experiments/dataset-panel";
import { emptyFields, ExperimentFieldsForm, toPayload, validateFields, type ExperimentFields } from "@/features/experiments/experiment-form";
import { UploadDropzone } from "@/features/experiments/upload-dropzone";
import { api } from "@/services/api";
import type { Dataset, Experiment } from "@/types/api";

export default function UploadPage() {
  const [fields, setFields] = useState<ExperimentFields>(emptyFields());
  const [exp, setExp] = useState<Experiment | null>(null);
  const [ds, setDs] = useState<Dataset | null>(null);
  const [segMode, setSegMode] = useState("first");
  const [winEnd, setWinEnd] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const create = async () => {
    const v = validateFields(fields);
    if (v) { setErr(v); return; }
    setErr(null);
    try { setExp(await api.experiments.create(toPayload(fields))); toast.success("Experiment created. Now upload the recording."); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="space-y-6">
      <PageHeader title="Upload a recording" description="Create an experiment, upload a recording and let the platform inspect it. Original files are stored unchanged and can be downloaded at any time." />
      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3"><CardHeader><CardTitle>1. Describe the experiment</CardTitle><CardDescription>{exp ? `Created "${exp.name}".` : "Required: a name. Composition helps material comparison."}</CardDescription></CardHeader>
          <CardContent className="space-y-4">
            <fieldset disabled={!!exp} className="disabled:opacity-60"><ExperimentFieldsForm value={fields} onChange={setFields} /></fieldset>
            {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
            {!exp && <div className="flex justify-end"><Button onClick={create}>Create experiment<ArrowRight /></Button></div>}
          </CardContent></Card>
        <Card className="lg:col-span-2"><CardHeader><CardTitle>2. Upload the recording</CardTitle><CardDescription>Choose which captures to analyse before uploading (you can change this later).</CardDescription></CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5"><Label>Captures</Label><Select value={segMode} onValueChange={setSegMode}><SelectTrigger aria-label="Captures"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="first">First capture</SelectItem><SelectItem value="concatenate">Concatenate all</SelectItem></SelectContent></Select></div>
              <div className="space-y-1.5"><Label htmlFor="up-end">Analysis window end (s)</Label><Input id="up-end" value={winEnd} onChange={(e) => setWinEnd(e.target.value)} placeholder="e.g. 500" /></div>
            </div>
            {exp ? <UploadDropzone experimentId={exp.id} onUploaded={setDs} options={{ segment_mode: segMode, window_end_s: winEnd ? Number(winEnd) : null }} />
              : <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">Create the experiment first.</p>}
          </CardContent></Card>
      </div>
      {ds && exp && (
        <div className="space-y-4 animate-fade-in">
          <DatasetCard ds={ds} onChange={setDs} />
          <Card><CardContent className="flex flex-col items-start justify-between gap-4 p-5 sm:flex-row sm:items-center">
            <div><p className="text-sm font-semibold">3. Analyse</p><p className="text-sm text-muted-foreground">Runs tap detection, feature extraction, anomaly detection, drift analysis and compensation.</p></div>
            <div className="flex items-center gap-3"><AnalysisRunner experimentId={exp.id} disabled={ds.status !== "ready"} />
              <Button variant="outline" asChild><Link href={`/experiments/${exp.id}`}>Open experiment</Link></Button></div>
          </CardContent></Card>
        </div>
      )}
    </div>
  );
}
