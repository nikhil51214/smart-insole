"use client";
import { useEffect, useState } from "react";
import { RotateCcw, Save } from "lucide-react";
import { useTheme } from "next-themes";
import { toast } from "sonner";
import { ErrorState, KV, LoadingBlock, NumberField, PageHeader } from "@/components/common/page";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useApi } from "@/hooks/use-api";
import { api, API_URL } from "@/services/api";

type S = Record<string, Record<string, unknown> & unknown>;

export default function SettingsPage() {
  const { data, error, loading, reload } = useApi(() => api.settings.get(), []);
  const health = useApi(() => api.health(), []);
  const [v, setV] = useState<S | null>(null);
  const { resolvedTheme, setTheme } = useTheme();
  useEffect(() => { if (data) setV(JSON.parse(JSON.stringify(data.values))); }, [data]);
  if (loading || !v) return error ? <ErrorState message={error} onRetry={reload} /> : <LoadingBlock />;
  const td = v.tap_detection as Record<string, unknown>;
  const an = v.anomaly as Record<string, unknown>;
  const dr = v.drift as Record<string, unknown>;
  const cp = v.compensation as Record<string, unknown>;
  const setIn = (sec: string, k: string, val: unknown) => setV((x) => ({ ...x!, [sec]: { ...(x![sec] as object), [k]: val } }));
  const save = async () => {
    try { const r = await api.settings.put(v); setV(r.values as S); toast.success("Default analysis settings saved", { description: "They apply to the next analysis run." }); }
    catch (e) { toast.error((e as Error).message); }
  };
  const reset = async () => { const r = await api.settings.reset(); setV(r.values as S); toast.success("Settings reset to defaults"); };
  return (
    <div className="space-y-5">
      <PageHeader title="Settings" description="Default parameters used by the analysis pipeline. Stored in the database."
        actions={<><ConfirmDialog title="Reset all settings?" description="All defaults return to their original values." confirmLabel="Reset" onConfirm={reset} trigger={<Button variant="outline"><RotateCcw />Reset</Button>} />
          <Button onClick={save}><Save />Save</Button></>} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardHeader><CardTitle>Signal processing</CardTitle></CardHeader><CardContent className="space-y-3">
          <div className="space-y-1.5"><Label>Mains frequency</Label><Select value={String(v.mains_frequency_hz)} onValueChange={(x) => setV({ ...v, mains_frequency_hz: Number(x) as unknown as S[string] })}>
            <SelectTrigger aria-label="Mains frequency"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="50">50 Hz (India, Europe)</SelectItem><SelectItem value="60">60 Hz (Americas)</SelectItem></SelectContent></Select></div>
          <p className="text-xs text-muted-foreground">Default preprocessing: {(v.preprocessing as unknown as { type: string }[]).map((s) => s.type).join(" → ")}</p>
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Tap detection</CardTitle></CardHeader><CardContent className="grid grid-cols-2 gap-3">
          <NumberField label="High threshold" unit="σ" value={td.threshold_k as number} onChange={(x) => setIn("tap_detection", "threshold_k", x ?? 5)} step={0.5} />
          <NumberField label="Hysteresis low" unit="σ" value={td.hysteresis_low_k as number} onChange={(x) => setIn("tap_detection", "hysteresis_low_k", x ?? 2)} step={0.5} />
          <NumberField label="Periodic accept" unit="σ" value={td.accept_k as number} onChange={(x) => setIn("tap_detection", "accept_k", x ?? 3)} step={0.5} />
          <NumberField label="Edge guard" unit="s" value={td.edge_guard_s as number} onChange={(x) => setIn("tap_detection", "edge_guard_s", x ?? 0.5)} step={0.1} />
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Anomaly detection</CardTitle></CardHeader><CardContent className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5"><Label>Method</Label><Select value={String(an.method)} onValueChange={(x) => setIn("anomaly", "method", x)}><SelectTrigger aria-label="Default anomaly method"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="isolation_forest">Isolation Forest</SelectItem><SelectItem value="lof">LOF</SelectItem><SelectItem value="robust_z">Robust z</SelectItem></SelectContent></Select></div>
          <NumberField label="Contamination" value={an.contamination as number} onChange={(x) => setIn("anomaly", "contamination", x ?? 0.01)} step={0.005} />
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Drift &amp; compensation</CardTitle></CardHeader><CardContent className="grid grid-cols-2 gap-3">
          <NumberField label="Comparison window" unit="s" value={dr.window_s as number} onChange={(x) => setIn("drift", "window_s", x ?? 50)} step={5} />
          <NumberField label="Moving window" unit="s" value={dr.moving_window_s as number} onChange={(x) => setIn("drift", "moving_window_s", x ?? 20)} step={5} />
          <div className="space-y-1.5"><Label>Compensation method</Label><Select value={String(cp.method)} onValueChange={(x) => setIn("compensation", "method", x)}><SelectTrigger aria-label="Default compensation"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="moving_reference">Moving reference</SelectItem><SelectItem value="kalman">Kalman</SelectItem><SelectItem value="model_gain">Model gain</SelectItem><SelectItem value="robust_normalization">Robust normalization</SelectItem></SelectContent></Select></div>
          <NumberField label="Reference window" unit="s" value={cp.window_s as number} onChange={(x) => setIn("compensation", "window_s", x ?? 30)} step={5} />
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Appearance</CardTitle></CardHeader><CardContent><label className="flex items-center justify-between text-sm">Dark mode
          <Switch checked={resolvedTheme === "dark"} onCheckedChange={(c) => setTheme(c ? "dark" : "light")} aria-label="Dark mode" /></label></CardContent></Card>
        <Card><CardHeader><CardTitle>API connection</CardTitle><CardDescription>Configured with NEXT_PUBLIC_API_URL</CardDescription></CardHeader><CardContent>
          <KV items={[["Endpoint", API_URL], ["Status", health.data?.status ?? (health.error ? "unreachable" : "…")], ["Database", health.data?.database ?? "–"], ["Upload limit", health.data ? `${health.data.max_upload_mb} MB` : "–"]]} />
        </CardContent></Card>
      </div>
    </div>
  );
}
