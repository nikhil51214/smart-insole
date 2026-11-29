"use client";
import { useState } from "react";
import { Play } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/misc";
import { api, waitForJob } from "@/services/api";
import type { Job } from "@/types/api";

export function AnalysisRunner({ experimentId, disabled, onDone, label = "Run analysis", size = "default" }: {
  experimentId: string; disabled?: boolean; onDone?: () => void; label?: string; size?: "default" | "sm" }) {
  const [job, setJob] = useState<Job | null>(null);
  const running = job?.status === "queued" || job?.status === "running";
  const run = async () => {
    try {
      const j = await api.experiments.analyze(experimentId);
      setJob(j);
      const final = await waitForJob(j.id, setJob);
      if (final.status === "done") { toast.success("Analysis complete", { description: `${final.result?.n_taps ?? 0} taps analysed.` }); onDone?.(); }
      else toast.error("Analysis failed", { description: final.error || undefined });
    } catch (e) { toast.error("Could not start analysis", { description: (e as Error).message }); }
  };
  return (
    <div className="flex min-w-[220px] flex-col gap-1.5">
      <Button onClick={run} disabled={disabled || running} size={size}><Play />{running ? "Analysing…" : label}</Button>
      {running && <><Progress value={job?.progress || 0} /><p className="text-[11px] text-muted-foreground">{job?.message || "Queued"}</p></>}
    </div>
  );
}
