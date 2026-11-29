"use client";
import * as React from "react";
import { AlertCircle, Inbox, Loader2 } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn, compositionLabel, colorFor, displayName } from "@/lib/utils";
import type { Experiment } from "@/types/api";

export function PageHeader({ title, description, actions, badge }: { title: string; description?: string; actions?: React.ReactNode; badge?: React.ReactNode }) {
  return (
    <header className="mb-6 flex flex-col gap-4 border-b pb-5 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5"><h1 className="text-[22px] font-semibold leading-tight tracking-[-0.01em]">{title}</h1>{badge}</div>
        {description && <p className="mt-1.5 max-w-[68ch] text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** Instrument-style readout panel: one sheet divided by hairlines, not a row of separate cards. */
export function Readouts({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn("grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border md:grid-cols-3 xl:grid-cols-[repeat(auto-fit,minmax(150px,1fr))]", className)}>{children}</div>;
}

export function StatCard({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; icon?: React.ElementType; accent?: string; tone?: "warning" | "danger" }) {
  return (
    <div className="min-w-0 bg-card px-4 py-3.5">
      <p className="text-[13px] text-muted-foreground">{label}</p>
      <p className={cn("mt-1 text-[22px] font-semibold leading-tight tabular", tone === "warning" && "text-warning", tone === "danger" && "text-destructive")}>{value}</p>
      {hint && <p className="mt-1 text-xs leading-snug text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function EmptyState({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed bg-card/50 px-6 py-14 text-center" data-testid="empty-state">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-muted"><Inbox className="h-5 w-5 text-muted-foreground" /></div>
      <p className="text-sm font-medium">{title}</p>
      {description && <p className="mt-1 max-w-md text-sm text-muted-foreground">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-xl border border-red-500/25 bg-red-500/[0.06] px-4 py-3 text-sm text-red-800 dark:text-red-200">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="flex-1"><p className="font-medium">Something went wrong</p><p className="opacity-90">{message}</p></div>
      {onRetry && <Button size="sm" variant="outline" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

export function LoadingBlock({ rows = 3, className }: { rows?: number; className?: string }) {
  return <div className={cn("space-y-3", className)}>{Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-24 w-full" />)}</div>;
}

export function Spinner({ className }: { className?: string }) { return <Loader2 className={cn("h-4 w-4 animate-spin", className)} />; }

export function SyntheticBadge() { return <Badge variant="synthetic">Synthetic</Badge>; }

export function CompositionDot({ c, i = 0 }: { c: number | null; i?: number }) {
  return <span aria-hidden="true" className="inline-block h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: colorFor(c, i) }} />;
}

export function ExperimentPicker({ experiments, value, onChange, label = "Experiment", requireAnalysis }: {
  experiments: Experiment[]; value: string | null; onChange: (id: string) => void; label?: string; requireAnalysis?: boolean }) {
  return (
    <Select value={value ?? undefined} onValueChange={onChange}>
      <SelectTrigger className="w-full sm:w-[320px]" aria-label={label}><SelectValue placeholder="Select an experiment" /></SelectTrigger>
      <SelectContent>
        {experiments.map((e, i) => (
          <SelectItem key={e.id} value={e.id} disabled={requireAnalysis && !e.latest?.feature_set_id}>
            <span className="flex items-center gap-2"><CompositionDot c={e.composition_wt_pct} i={i} />{displayName(e.name)}
              {e.is_synthetic && <span className="text-violet-700 dark:text-violet-300">(synthetic)</span>}</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function NeedsAnalysis({ experimentId }: { experimentId?: string }) {
  return (
    <EmptyState title="This experiment has not been analysed yet"
      description="Run the analysis pipeline (tap detection, anomaly detection, drift analysis and compensation) from the experiment page."
      action={<Button asChild><Link href={experimentId ? `/experiments/${experimentId}` : "/experiments"}>Open experiment</Link></Button>} />
  );
}

export function NumberField({ label, value, onChange, step = 0.1, min, max, unit, hint }: {
  label: string; value: number | null | undefined; onChange: (v: number | null) => void; step?: number; min?: number; max?: number; unit?: string; hint?: string }) {
  const id = React.useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-[13px] font-medium">{label}{unit && <span className="ml-1 font-normal text-muted-foreground">({unit})</span>}</label>
      <input id={id} type="number" step={step} min={min} max={max} value={value ?? ""} placeholder="auto"
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        className="flex h-9 w-full rounded-md border border-input bg-card px-3 text-sm tabular placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" />
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function KV({ items, cols = 2 }: { items: [string, React.ReactNode][]; cols?: 1 | 2 }) {
  return (
    <dl className={`grid grid-cols-1 gap-x-8 text-[13.5px] ${cols === 2 ? "sm:grid-cols-2" : ""}`}>
      {items.map(([k, v]) => (
        <div key={k} className="flex min-w-0 items-baseline justify-between gap-4 border-b py-2">
          <dt className="min-w-0 text-muted-foreground">{k}</dt><dd className="min-w-0 break-words text-right font-medium tabular">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function SourceTag({ kind }: { kind: "measured" | "model" | "synthetic" | "future" }) {
  const m = { measured: ["Measured", "success"], model: ["Model", "default"], synthetic: ["Synthetic", "synthetic"], future: ["Needs walking data", "warning"] } as const;
  const [label, variant] = m[kind];
  return <Badge variant={variant}>{label}</Badge>;
}
