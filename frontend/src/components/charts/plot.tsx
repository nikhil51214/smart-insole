"use client";
import dynamic from "next/dynamic";
import { useTheme } from "next-themes";
import type { Config, Data, Layout } from "plotly.js";
import { Skeleton } from "@/components/ui/misc";

const Plotly = dynamic(async () => {
  const Plotly = (await import("plotly.js-dist-min")).default;
  const createPlotlyComponent = (await import("react-plotly.js/factory")).default;
  return createPlotlyComponent(Plotly);
}, { ssr: false, loading: () => <Skeleton className="h-full w-full" /> });

let webglOk: boolean | null = null;
/** WebGL traces render a blank notice on machines without GPU support, so fall back to SVG traces there. */
function hasWebGL(): boolean {
  if (webglOk !== null) return webglOk;
  try { const c = document.createElement("canvas"); webglOk = !!(c.getContext("webgl") || c.getContext("experimental-webgl")); }
  catch { webglOk = false; }
  return webglOk;
}

/** Touch screens have no hover, so Plotly would pin its toolbar over the chart; drop it there (pinch-zoom still works). */
function coarsePointer(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
}

export interface PlotProps { data: Data[]; layout?: Partial<Layout>; height?: number; filename?: string; className?: string; config?: Partial<Config> }

/** Interactive chart: zoom, pan, hover, legend toggling, range selection and PNG export (camera icon). */
export function Plot({ data, layout = {}, height = 340, filename = "chart", className, config }: PlotProps) {
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  const fg = dark ? "#cbd5e1" : "#3b4654";
  const grid = dark ? "rgba(148,163,184,0.12)" : "rgba(15,23,42,0.07)";
  const zero = dark ? "rgba(203,213,225,0.35)" : "rgba(24,32,42,0.3)";
  const axis = (a?: Partial<Layout["xaxis"]>) => ({ gridcolor: grid, zerolinecolor: zero, linecolor: grid, tickfont: { size: 11 }, title: { font: { size: 12 } }, automargin: true, ...a });
  const base: Partial<Layout> = {
    autosize: true, height, margin: { l: 56, r: 16, t: 36, b: 44 },
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "IBM Plex Sans, system-ui, sans-serif", size: 12, color: fg },
    legend: { orientation: "h", y: 1.0, yanchor: "bottom", x: 0, font: { size: 12 } },
    hoverlabel: { font: { family: "IBM Plex Sans, sans-serif", size: 12 } },
    colorway: ["#257de0", "#f47230", "#00b894", "#e09a00", "#7b61ff", "#d64545"],
    bargap: 0.35,
    modebar: { bgcolor: "rgba(0,0,0,0)", color: dark ? "#64748b" : "#94a3b8", activecolor: dark ? "#e2e8f0" : "#1e293b", orientation: "h" },
    ...layout,
    xaxis: axis(layout.xaxis), yaxis: axis(layout.yaxis),
    ...(layout.yaxis2 ? { yaxis2: axis(layout.yaxis2) } : {}),
    ...(layout.xaxis2 ? { xaxis2: axis(layout.xaxis2) } : {}),
  };
  return (
    <div className={className} style={{ height }} data-testid="plot">
      <Plotly data={typeof window !== "undefined" && !hasWebGL() ? data.map((d) => (d.type === "scattergl" ? { ...d, type: "scatter" } : d)) as Data[] : data} layout={base} useResizeHandler style={{ width: "100%", height: "100%" }}
        config={{ displaylogo: false, displayModeBar: coarsePointer() ? false : "hover", responsive: true, toImageButtonOptions: { format: "png", filename, scale: 2 },
          modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"], ...config }} />
    </div>
  );
}
