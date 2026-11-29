import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function fmt(v: number | null | undefined, digits = 3, unit = ""): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const a = Math.abs(v);
  const s = a !== 0 && (a < 1e-3 || a >= 1e5) ? v.toExponential(2) : Number(v.toPrecision(digits)).toString();
  return unit ? `${s} ${unit}` : s;
}

export function pct(v: number | null | undefined, digits = 1, signed = true): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return `${signed && v > 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

export function compositionLabel(c: number | null | undefined) {
  return c === null || c === undefined ? "—" : `${c} wt%`;
}

export const COMPOSITION_COLORS: Record<string, string> = { "0": "#257de0", "10": "#f47230", "20": "#00b894", "30": "#e09a00" };
const FALLBACK = ["#7b61ff", "#d64545", "#0891b2", "#a16207", "#be185d", "#4d7c0f"];
export function colorFor(composition: number | null | undefined, i = 0) {
  if (composition !== null && composition !== undefined && COMPOSITION_COLORS[String(composition)]) return COMPOSITION_COLORS[String(composition)];
  return FALLBACK[i % FALLBACK.length];
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Axis range covering the bulk of the data (0.5th to 99.5th percentile, padded), so a few spikes do not flatten a plot. */
export function robustRange(values: (number | null | undefined)[], pad = 0.12): [number, number] | undefined {
  const v = values.filter((x): x is number => typeof x === "number" && Number.isFinite(x)).sort((a, b) => a - b);
  if (v.length < 20) return undefined;
  const q = (p: number) => v[Math.min(v.length - 1, Math.max(0, Math.round(p * (v.length - 1))))];
  const lo = q(0.005), hi = q(0.995), span = hi - lo || Math.abs(hi) || 1;
  return [lo - pad * span, hi + pad * span];
}

/** Display name without a stored "[SYNTHETIC]" prefix; synthetic data are marked with a badge instead. */
export const displayName = (name: string) => name.replace(/^\[SYNTHETIC\]\s*/i, "");
