"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { CompositionDot, ExperimentPicker, SyntheticBadge } from "@/components/common/page";
import { cn, colorFor, fmt } from "@/lib/utils";
import { api } from "@/services/api";
import type { Dataset, Experiment, TapSummary } from "@/types/api";

const TRACE_STEPS = [{ type: "mains_subtract" as const, freq_hz: 50, harmonics: 4 }, { type: "baseline" as const, method: "rolling_median", window_s: 1 }];

/** Two seconds of the processed recording, drawn from the API: the one place the raw instrument trace is always visible. */
export function TraceThumb({ datasetId, color, start = 20, seconds = 2, className }: { datasetId: string; color: string; start?: number; seconds?: number; className?: string }) {
  const [pts, setPts] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    setPts(null); setFailed(false);
    api.datasets.signal(datasetId, { steps: TRACE_STEPS, start_s: start, end_s: start + seconds, max_points: 500 })
      .then((s) => {
        if (!alive) return;
        const { t, v } = s.processed;
        const lo = Math.min(...v), hi = Math.max(...v), t0 = t[0], span = (t[t.length - 1] - t0) || 1;
        setPts(t.map((x, i) => `${(((x - t0) / span) * 240).toFixed(1)},${(36 - ((v[i] - lo) / ((hi - lo) || 1)) * 32).toFixed(1)}`).join(" "));
      })
      .catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [datasetId, start, seconds]);
  return (
    <figure className={cn("relative h-10 w-[240px] shrink-0", className)}>
      <svg viewBox="0 0 240 40" preserveAspectRatio="none" className="h-full w-full" role="img"
        aria-label={`Processed signal from ${start} to ${start + seconds} s`}>
        <line x1="0" x2="240" y1="20" y2="20" className="stroke-border" strokeDasharray="2 3" />
        {pts && <polyline points={pts} fill="none" stroke={color} strokeWidth="1.2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />}
      </svg>
      {!pts && <span className="absolute inset-0 flex items-center text-xs text-muted-foreground">{failed ? "Trace unavailable" : "Loading trace"}</span>}
      <figcaption className="sr-only">{`${seconds} s of the processed signal`}</figcaption>
    </figure>
  );
}

const CAVEAT_NAMES: [RegExp, string][] = [
  [/vertical resolution/i, "coarse ADC resolution"], [/noise alone|noise-only/i, "signal near the noise floor"],
  [/sampling phase/i, "sampling-phase variation"], [/samples at half height/i, "pulses under-sampled"],
  [/exact copy/i, "duplicated capture"], [/concatenat|separate captures/i, "captures joined"], [/force reference/i, "no force reference"],
];
const caveatName = (w: string) => CAVEAT_NAMES.find(([re]) => re.test(w))?.[1] ?? w.split(/[.:;]/)[0].toLowerCase();

/**
 * Header strip for per-recording pages: which recording is open, how it was acquired, a live trace, and the measurement
 * caveats that bound every number on the page, summarised in one line with the details on demand.
 */
export function RecordingBar({ experiments, experiment, dataset, onSelect, requireAnalysis, extraCaveats = [] }: {
  experiments: Experiment[]; experiment: Experiment | null; dataset: Dataset | null; onSelect: (id: string) => void;
  requireAnalysis?: boolean; extraCaveats?: (string | null | undefined)[] }) {
  const [summary, setSummary] = useState<TapSummary | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let alive = true;
    setSummary(null);
    if (dataset && experiment?.latest?.feature_set_id) api.taps.latest(dataset.id).then((f) => alive && setSummary(f.summary)).catch(() => null);
    return () => { alive = false; };
  }, [dataset, experiment?.latest?.feature_set_id]);
  const diag = (summary?.amplitude_diagnostics ?? {}) as Record<string, number | boolean | string[] | undefined>;
  const caveats = useMemo(() => [...new Set([...(diag.warnings as string[] | undefined ?? []), summary?.resolution_warning,
    ...(dataset?.inspection?.warnings ?? []).filter((w) => /exact copy/i.test(w)), ...extraCaveats].filter(Boolean) as string[])],
  [diag.warnings, summary?.resolution_warning, dataset?.inspection?.warnings, extraCaveats]);
  const idx = experiments.findIndex((e) => e.id === experiment?.id);
  const color = colorFor(experiment?.composition_wt_pct ?? null, idx);
  const ratio = diag.vpp_to_noise_floor_ratio as number | undefined;
  const fs = dataset?.inspection?.sampling_interval_s;
  const readouts: [string, string, boolean?][] = [
    ["Sampling", fs ? `${fmt(fs * 1000, 3)} ms` : "–"],
    ["ADC step", diag.adc_step_v != null ? `${fmt((diag.adc_step_v as number) * 1000, 2)} mV` : "–"],
    ["Taps", summary ? summary.n_taps.toLocaleString() : "–"],
    ["Signal / noise floor", ratio != null ? `${ratio.toFixed(1)}×` : "–", ratio != null && ratio < 2],
  ];
  return (
    <section aria-label="Open recording" className="mb-6 rounded-lg border bg-card">
      <div className="flex flex-col gap-4 px-4 py-3 xl:flex-row xl:items-center">
        <div className="flex min-w-0 items-center gap-3">
          <span aria-hidden="true" className="h-9 w-1 shrink-0 rounded-full" style={{ background: color }} />
          <ExperimentPicker experiments={experiments} value={experiment?.id ?? null} onChange={onSelect} requireAnalysis={requireAnalysis} label="Recording" />
          {experiment?.is_synthetic && <SyntheticBadge />}
        </div>
        {dataset && <TraceThumb datasetId={dataset.id} color={color} className="hidden md:block" />}
        <dl className="grid flex-1 grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
          {readouts.map(([k, v, bad]) => (
            <div key={k} className="min-w-0"><dt className="text-xs text-muted-foreground">{k}</dt>
              <dd className={cn("font-medium tabular", bad && "text-warning")}>{v}</dd></div>
          ))}
        </dl>
      </div>
      {caveats.length > 0 && (
        <div className="border-t">
          <button onClick={() => setOpen((o) => !o)} aria-expanded={open}
            className="flex w-full items-start gap-2 px-4 py-2.5 text-left text-[13px] hover:bg-muted/60">
            <span className="mt-[3px] h-2 w-2 shrink-0 rounded-full bg-[hsl(36_90%_45%)]" aria-hidden="true" />
            <span className="flex-1"><span className="font-medium">{caveats.length} measurement caveat{caveats.length > 1 ? "s" : ""}:</span>{" "}
              <span className="text-muted-foreground">{caveats.map(caveatName).join(", ")}</span></span>
            <span className="flex shrink-0 items-center gap-1 text-primary">{open ? "Hide" : "Details"}<ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} /></span>
          </button>
          {open && <ul className="space-y-2 px-4 pb-3 pl-8 text-[13px] leading-relaxed text-muted-foreground">
            {caveats.map((w) => <li key={w} className="list-disc">{w}</li>)}
            <li className="list-none pt-1"><Link className="text-primary underline-offset-2 hover:underline" href={experiment ? `/experiments/${experiment.id}` : "/experiments"}>Open the recording&apos;s inspection report</Link></li>
          </ul>}
        </div>
      )}
    </section>
  );
}

export { CompositionDot };
