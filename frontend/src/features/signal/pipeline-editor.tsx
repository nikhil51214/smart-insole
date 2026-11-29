"use client";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { FilterStep } from "@/types/api";

export const STEP_DEFAULTS: Record<FilterStep["type"], FilterStep> = {
  mains_subtract: { type: "mains_subtract", freq_hz: 50, harmonics: 4 },
  notch: { type: "notch", freq_hz: 50, q: 15, harmonics: 4 },
  baseline: { type: "baseline", method: "rolling_median", window_s: 1 },
  lowpass: { type: "lowpass", cutoff_hz: 40, order: 4 },
  highpass: { type: "highpass", cutoff_hz: 0.5, order: 2 },
  median: { type: "median", window_ms: 12 },
  moving_average: { type: "moving_average", window_ms: 12 },
  normalize: { type: "normalize", method: "robust_z" },
};
const LABELS: Record<FilterStep["type"], string> = { mains_subtract: "Mains subtraction (tracked)", notch: "Notch (mains)", baseline: "Baseline correction", lowpass: "Butterworth low-pass",
  highpass: "Butterworth high-pass", median: "Median filter", moving_average: "Moving average", normalize: "Normalization" };
const PARAMS: Record<FilterStep["type"], [keyof FilterStep, string, number][]> = {
  mains_subtract: [["freq_hz", "Hz", 1], ["harmonics", "harmonics", 1]],
  notch: [["freq_hz", "Hz", 1], ["q", "Q", 1], ["harmonics", "harmonics", 1]],
  baseline: [["window_s", "window s", 0.1]],
  lowpass: [["cutoff_hz", "cutoff Hz", 1], ["order", "order", 1]],
  highpass: [["cutoff_hz", "cutoff Hz", 0.1], ["order", "order", 1]],
  median: [["window_ms", "window ms", 1]],
  moving_average: [["window_ms", "window ms", 1]],
  normalize: [],
};

export function PipelineEditor({ steps, onChange }: { steps: FilterStep[]; onChange: (s: FilterStep[]) => void }) {
  const update = (i: number, patch: Partial<FilterStep>) => onChange(steps.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const move = (i: number, d: number) => { const s = [...steps]; const [x] = s.splice(i, 1); s.splice(i + d, 0, x); onChange(s); };
  return (
    <div className="space-y-2">
      {steps.length === 0 && <p className="text-xs text-muted-foreground">No processing: the raw signal is shown.</p>}
      {steps.map((s, i) => (
        <div key={i} className="rounded-lg border bg-muted/30 p-2.5">
          <div className="flex items-center gap-2">
            <Switch checked={s.enabled !== false} onCheckedChange={(v) => update(i, { enabled: v })} aria-label={`Enable ${LABELS[s.type]}`} />
            <span className="flex-1 text-[13px] font-medium">{i + 1}. {LABELS[s.type]}</span>
            <button aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)} className="text-muted-foreground disabled:opacity-30"><ArrowUp className="h-3.5 w-3.5" /></button>
            <button aria-label="Move down" disabled={i === steps.length - 1} onClick={() => move(i, 1)} className="text-muted-foreground disabled:opacity-30"><ArrowDown className="h-3.5 w-3.5" /></button>
            <button aria-label="Remove step" onClick={() => onChange(steps.filter((_, j) => j !== i))} className="text-muted-foreground hover:text-destructive"><Trash2 className="h-3.5 w-3.5" /></button>
          </div>
          {(PARAMS[s.type].length > 0 || s.type === "normalize" || s.type === "baseline") && (
            <div className="mt-2 flex flex-wrap gap-2 pl-11">
              {PARAMS[s.type].map(([k, label, step]) => (
                <label key={k} className="flex items-center gap-1.5 text-[11px] text-muted-foreground">{label}
                  <input type="number" step={step} value={(s[k] as number) ?? ""} onChange={(e) => update(i, { [k]: e.target.value === "" ? undefined : Number(e.target.value) })}
                    className="h-7 w-20 rounded border bg-card px-2 text-xs text-foreground tabular" /></label>
              ))}
              {s.type === "normalize" && <Select value={s.method || "robust_z"} onValueChange={(v) => update(i, { method: v })}><SelectTrigger className="h-7 w-36 text-xs" aria-label="Normalization method"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="robust_z">Robust z</SelectItem><SelectItem value="zscore">Z-score</SelectItem><SelectItem value="minmax">Min-max</SelectItem></SelectContent></Select>}
              {s.type === "baseline" && <Select value={s.method || "rolling_median"} onValueChange={(v) => update(i, { method: v })}><SelectTrigger className="h-7 w-40 text-xs" aria-label="Baseline method"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="rolling_median">Rolling median</SelectItem><SelectItem value="linear">Linear detrend</SelectItem></SelectContent></Select>}
            </div>
          )}
        </div>
      ))}
      <Select value="" onValueChange={(v) => onChange([...steps, { ...STEP_DEFAULTS[v as FilterStep["type"]] }])}>
        <SelectTrigger className="h-8 text-xs" aria-label="Add processing step"><span className="flex items-center gap-1.5 text-muted-foreground"><Plus className="h-3.5 w-3.5" />Add processing step</span></SelectTrigger>
        <SelectContent>{(Object.keys(LABELS) as FilterStep["type"][]).map((k) => <SelectItem key={k} value={k}>{LABELS[k]}</SelectItem>)}</SelectContent>
      </Select>
      {steps.length > 0 && <Button variant="ghost" size="sm" onClick={() => onChange([])} className="w-full text-xs">Clear all</Button>}
    </div>
  );
}
