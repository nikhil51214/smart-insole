"use client";
import { useRef, useState } from "react";
import { FileUp } from "lucide-react";
import { toast } from "sonner";
import { Spinner } from "@/components/common/page";
import { cn } from "@/lib/utils";
import { api } from "@/services/api";
import type { Dataset } from "@/types/api";

const ACCEPT = [".csv", ".txt", ".tsv", ".dat", ".xlsx"];
const MAX_MB = 100;

export function validateFile(f: File): string | null {
  const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
  if (!ACCEPT.includes(ext)) return `Unsupported file type ${ext}. Use CSV, TXT, TSV, DAT or XLSX.`;
  if (f.size === 0) return "The file is empty.";
  if (f.size > MAX_MB * 1024 * 1024) return `File is larger than ${MAX_MB} MB.`;
  return null;
}

export function UploadDropzone({ experimentId, onUploaded, options }: { experimentId: string; onUploaded: (d: Dataset) => void;
  options?: { segment_mode?: string; window_start_s?: number | null; window_end_s?: number | null } }) {
  const ref = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const upload = async (f: File) => {
    const err = validateFile(f);
    if (err) { toast.error(err); return; }
    setBusy(true);
    try { const d = await api.experiments.upload(experimentId, f, options); toast.success(`Uploaded ${f.name}`, { description: d.status === "ready" ? "Columns detected automatically." : "Please confirm the column mapping." }); onUploaded(d); }
    catch (e) { toast.error("Upload failed", { description: (e as Error).message }); } finally { setBusy(false); }
  };
  return (
    <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) upload(f); }}
      className={cn("flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors", drag ? "border-primary bg-accent" : "border-border bg-muted/30")}>
      {busy ? <Spinner className="h-6 w-6 text-primary" /> : <FileUp className="h-7 w-7 text-muted-foreground" />}
      <p className="mt-3 text-sm font-medium">{busy ? "Uploading and inspecting…" : "Drop a recording here or choose a file"}</p>
      <p className="mt-1 text-xs text-muted-foreground">CSV, TXT, TSV, DAT or XLSX up to {MAX_MB} MB. Instrument headers are detected automatically.</p>
      <input ref={ref} type="file" accept={ACCEPT.join(",")} className="hidden" data-testid="file-input" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
      <button type="button" disabled={busy} onClick={() => ref.current?.click()} className="mt-4 rounded-md border bg-card px-3 py-1.5 text-sm font-medium shadow-sm hover:bg-accent">Choose file</button>
    </div>
  );
}
