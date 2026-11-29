"use client";
import { useEffect, useState } from "react";
import { Play, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Plot } from "@/components/charts/plot";
import { ErrorState, KV, PageHeader, SourceTag, Spinner } from "@/components/common/page";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, Switch } from "@/components/ui/misc";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { fmt } from "@/lib/utils";
import { api } from "@/services/api";
import type { Optimization } from "@/types/api";

const TARGET_AXIS: Record<string, string> = {
  median_peak_to_peak_v: "Median peak-to-peak (V)", median_energy_v2s: "Median pulse energy (V²·s)",
  median_tap_snr_db: "Median tap SNR (dB)", score: "Weighted comparison score",
};

export default function OptimizationPage() {
  const refs = useApi(() => api.optimization.refs(), []);
  const [res, setRes] = useState<Optimization | null>(null);
  const [target, setTarget] = useState("median_peak_to_peak_v");
  const [useRefs, setUseRefs] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [nr, setNr] = useState({ composition: "", response: "", citation: "" });
  useEffect(() => { api.optimization.latest().then((r) => setRes(r ?? null)).catch(() => null); }, []);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await api.optimization.run({ target_metric: target, use_reference_points: useRefs })); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const addRef = async () => {
    const c = Number(nr.composition), r = Number(nr.response);
    if (nr.composition === "" || isNaN(c) || c < 0 || c > 100) return toast.error("Composition must be 0–100 wt%.");
    if (nr.response === "" || isNaN(r) || r < 0 || r > 1.5) return toast.error("Normalised response must be between 0 and 1.5.");
    if (nr.citation.trim().length < 10) return toast.error("A full citation is required for every reference point.");
    try { await api.optimization.addRef({ composition_wt_pct: c, normalized_response: r, citation: nr.citation.trim(), notes: null }); setNr({ composition: "", response: "", citation: "" }); refs.reload(); toast.success("Reference point added"); }
    catch (e) { toast.error((e as Error).message); }
  };
  const obsExp = res?.observations.filter((o) => o.source === "experiment") || [];
  const obsRef = res?.observations.filter((o) => o.source === "reference") || [];
  return (
    <div className="space-y-5">
      <PageHeader title="Material optimisation" badge={<SourceTag kind="model" />} description="Exploratory Gaussian-process regression and Bayesian optimisation to choose the next composition to fabricate." />
      <Alert tone="warning" title="Severe data limitation">With one recording per composition, the model interpolates between very few independent samples. Its suggestion is a guide for the next experiment, not a validated optimum.</Alert>
      <div className="grid gap-4 xl:grid-cols-[300px_1fr]">
        <Card className="h-fit"><CardHeader><CardTitle>Model inputs</CardTitle></CardHeader><CardContent className="space-y-4">
          <div className="space-y-1.5"><Label>Target response</Label><Select value={target} onValueChange={setTarget}><SelectTrigger aria-label="Target"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="median_peak_to_peak_v">Median peak-to-peak voltage</SelectItem><SelectItem value="median_energy_v2s">Median pulse energy</SelectItem>
              <SelectItem value="median_tap_snr_db">Median tap SNR</SelectItem><SelectItem value="score">Weighted comparison score</SelectItem></SelectContent></Select></div>
          <label className="flex items-center justify-between gap-2 text-sm"><span>Include published reference points<span className="block text-[11px] text-muted-foreground">Responses normalised to each source&apos;s maximum</span></span>
            <Switch checked={useRefs} onCheckedChange={setUseRefs} aria-label="Use reference points" /></label>
          <Button className="w-full" onClick={run} disabled={busy}>{busy ? <Spinner /> : <Play />}Run optimisation</Button>
          {res && <KV cols={1} items={[["Suggested next", `${res.suggested_next_composition_wt_pct} wt%`], ["Max information gain", `${res.max_information_gain_composition_wt_pct} wt%`],
            ["Predicted best (mean)", `${res.predicted_best_composition_wt_pct} wt%`], ["Experimental points", String(res.n_experimental_points)], ["Reference points", String(res.n_reference_points)]]} />}
        </CardContent></Card>
        <div className="min-w-0 space-y-4">
          {err && <ErrorState message={err} />}
          {res ? (<>
            <Card><CardHeader><CardTitle>Gaussian-process response surface</CardTitle><CardDescription>Measured points with the model&apos;s mean and 95% credible band. Kernel: <span className="tabular">{res.kernel}</span></CardDescription></CardHeader><CardContent>
              <Plot height={360} filename="gp_response" data={[
                { type: "scatter", mode: "lines", x: res.grid, y: res.upper95, line: { width: 0 }, showlegend: false, hoverinfo: "skip" },
                { type: "scatter", mode: "lines", x: res.grid, y: res.lower95, fill: "tonexty", fillcolor: "rgba(37,125,224,0.15)", line: { width: 0 }, name: "95% credible band" },
                { type: "scatter", mode: "lines", x: res.grid, y: res.mean, name: "Predicted mean", line: { color: "#257de0", width: 2 } },
                { type: "scatter", mode: "markers", x: obsExp.map((o) => o.x), y: obsExp.map((o) => o.y), name: "Measured", marker: { size: 11, color: "#f47230", line: { width: 1.5, color: "#fff" } } },
                ...(obsRef.length ? [{ type: "scatter" as const, mode: "markers" as const, x: obsRef.map((o) => o.x), y: obsRef.map((o) => o.y), name: "Published reference", marker: { size: 10, symbol: "diamond" as const, color: "#7b61ff" } }] : [])]}
                layout={{ xaxis: { title: { text: "BaTiO₃ loading (wt%)" } }, yaxis: { title: { text: res.normalized_scale ? "Normalised response" : TARGET_AXIS[res.target_metric] ?? res.target_metric } },
                  shapes: [{ type: "line", x0: res.suggested_next_composition_wt_pct, x1: res.suggested_next_composition_wt_pct, yref: "paper", y0: 0, y1: 1, line: { color: "#00b894", dash: "dash", width: 2 } }],
                  annotations: [{ x: res.suggested_next_composition_wt_pct, y: 0.02, yref: "paper", text: `Suggested next: ${res.suggested_next_composition_wt_pct} wt%`, showarrow: false, xanchor: "left", xshift: 6, yanchor: "bottom", font: { color: "#0b7a5e" } }] }} /></CardContent></Card>
            <Card><CardHeader><CardTitle>Acquisition functions</CardTitle><CardDescription className="first-letter:uppercase">{res.suggestion_rule}</CardDescription></CardHeader><CardContent className="space-y-1">
              <Plot height={200} filename="acquisition_ei" data={[{ type: "scatter", mode: "lines", x: res.grid, y: res.expected_improvement, name: "Expected improvement", line: { color: "#0b7a5e", width: 2 } }]}
                layout={{ xaxis: { title: { text: "" } }, yaxis: { title: { text: "Improvement" } }, showlegend: false, margin: { t: 12 } }} />
              <Plot height={220} filename="acquisition_info" data={[{ type: "scatter", mode: "lines", x: res.grid, y: res.information_gain, name: "Expected information gain", line: { color: "#2D44B0", width: 2 } }]}
                layout={{ xaxis: { title: { text: "BaTiO₃ loading (wt%)" } }, yaxis: { title: { text: "Info gain (nats)" } }, showlegend: false, margin: { t: 12 } }} /></CardContent></Card>
            <Alert tone="info">{res.limitation}</Alert></>) : <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">Run the optimisation to see the response surface.</CardContent></Card>}
          <Card><CardHeader><CardTitle>Published reference points</CardTitle><CardDescription>Only properly sourced data. Enter the response normalised to that study&apos;s maximum (0–1).</CardDescription></CardHeader>
            <CardContent className="space-y-3">
              {refs.data && refs.data.length > 0 && <Table label="Published reference points"><THead><TR><TH>wt%</TH><TH>Normalised</TH><TH>Citation</TH><TH><span className="sr-only">Actions</span></TH></TR></THead><TBody>{refs.data.map((r) => (
                <TR key={r.id}><TD>{r.composition_wt_pct}</TD><TD>{r.normalized_response}</TD><TD className="text-xs">{r.citation}</TD>
                  <TD><ConfirmDialog title="Delete reference point?" description={r.citation} onConfirm={async () => { await api.optimization.deleteRef(r.id); refs.reload(); }}
                    trigger={<Button variant="ghost" size="icon" aria-label="Delete reference"><Trash2 className="text-muted-foreground" /></Button>} /></TD></TR>))}</TBody></Table>}
              <div className="grid gap-2 md:grid-cols-[100px_120px_1fr_auto]">
                <Input aria-label="Reference composition" placeholder="wt%" value={nr.composition} onChange={(e) => setNr({ ...nr, composition: e.target.value })} />
                <Input aria-label="Normalised response" placeholder="0–1" value={nr.response} onChange={(e) => setNr({ ...nr, response: e.target.value })} />
                <Textarea aria-label="Citation" className="min-h-9" placeholder="Authors, title, journal, year, DOI" value={nr.citation} onChange={(e) => setNr({ ...nr, citation: e.target.value })} />
                <Button variant="outline" onClick={addRef}><Plus />Add</Button>
              </div></CardContent></Card>
        </div>
      </div>
    </div>
  );
}
