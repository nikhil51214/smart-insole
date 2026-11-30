import type {
  AnalysisConfig, AnomalyResult, ColumnMapping, CompareRow, Comparison, CompensationResult, Dataset, DriftResult, Experiment, FeatureSet,
  FilterStep, GaitDataset, Job, Optimization, Overview, PulseWave, ReferencePoint, Report, SignalView, Spectrum, TapParams, TapPreview,
} from "@/types/api";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "/api").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function request<T>(path: string, init?: RequestInit, retries = 2): Promise<T> {
  let res: Response | undefined;
  const jsonBody = typeof init?.body === "string";
  const headers = jsonBody ? { "Content-Type": "application/json", ...(init?.headers || {}) } : init?.headers;

  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      res = await fetch(`${API_URL}${path}`, { ...init, headers });
      if (res.status === 502 || res.status === 503 || res.status === 504) {
        if (attempt < retries) {
          await new Promise((r) => setTimeout(r, 1500));
          continue;
        }
      }
      break;
    } catch {
      if (attempt < retries) {
        await new Promise((r) => setTimeout(r, 1500));
        continue;
      }
      throw new ApiError(0, `Cannot reach the API at ${API_URL}. Is the backend running?`);
    }
  }

  if (!res || !res.ok) {
    let msg = res ? `${res.status} ${res.statusText}` : "No response from server";
    try {
      const body = await res?.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { loc?: string[]; msg: string }) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
    } catch { /* non-JSON error */ }
    throw new ApiError(res?.status ?? 0, msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

async function blob(path: string, init?: RequestInit): Promise<Blob> {
  const res = await fetch(`${API_URL}${path}`, { ...init, headers: typeof init?.body === "string" ? { "Content-Type": "application/json" } : undefined });
  if (!res.ok) throw new ApiError(res.status, `Download failed (${res.status})`);
  return res.blob();
}

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  health: () => request<{ status: string; database: string; max_upload_mb: number }>("/health"),
  overview: () => request<Overview>("/overview"),
  experiments: {
    list: () => request<Experiment[]>("/experiments"),
    get: (id: string) => request<Experiment>(`/experiments/${id}`),
    create: (body: Partial<Experiment>) => request<Experiment>("/experiments", { method: "POST", body: json(body) }),
    update: (id: string, body: Partial<Experiment>) => request<Experiment>(`/experiments/${id}`, { method: "PATCH", body: json(body) }),
    remove: (id: string) => request<void>(`/experiments/${id}`, { method: "DELETE" }),
    analyze: (id: string) => request<Job>(`/experiments/${id}/analyze`, { method: "POST" }),
    upload: (id: string, file: File, opts: { segment_mode?: string; window_start_s?: number | null; window_end_s?: number | null } = {}) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("segment_mode", opts.segment_mode || "first");
      if (opts.window_start_s != null) fd.append("window_start_s", String(opts.window_start_s));
      if (opts.window_end_s != null) fd.append("window_end_s", String(opts.window_end_s));
      return request<Dataset>(`/experiments/${id}/datasets`, { method: "POST", body: fd });
    },
  },
  datasets: {
    get: (id: string) => request<Dataset>(`/datasets/${id}`),
    preview: (id: string) => request<{ columns: string[]; rows: (number | null)[][]; metadata: Record<string, string>; n_rows: number }>(`/datasets/${id}/preview`),
    setMapping: (id: string, m: ColumnMapping) => request<Dataset>(`/datasets/${id}/mapping`, { method: "PUT", body: json(m) }),
    setConfig: (id: string, c: AnalysisConfig) => request<Dataset>(`/datasets/${id}/analysis-config`, { method: "PUT", body: json(c) }),
    downloadUrl: (id: string) => `${API_URL}/datasets/${id}/download`,
    signal: (id: string, body: { steps: FilterStep[]; start_s?: number | null; end_s?: number | null; max_points?: number; include_raw?: boolean }) =>
      request<SignalView>(`/datasets/${id}/signal`, { method: "POST", body: json(body) }),
    spectrum: (id: string, body: { steps: FilterStep[]; method: "fft" | "welch"; seconds?: number; max_frequency_hz?: number | null }) =>
      request<Spectrum>(`/datasets/${id}/spectrum`, { method: "POST", body: json(body) }),
    exportSignal: (id: string, body: { steps: FilterStep[]; start_s?: number | null; end_s?: number | null }) =>
      blob(`/datasets/${id}/signal/export`, { method: "POST", body: json(body) }),
  },
  taps: {
    preview: (dsId: string, body: { params: Partial<TapParams>; start_s: number; end_s: number }) =>
      request<TapPreview>(`/datasets/${dsId}/taps/preview`, { method: "POST", body: json(body) }),
    run: (dsId: string, params: Partial<TapParams>) => request<FeatureSet>(`/datasets/${dsId}/taps`, { method: "POST", body: json({ params }) }),
    latest: (dsId: string) => request<FeatureSet>(`/datasets/${dsId}/taps/latest`),
    csvUrl: (fsId: string) => `${API_URL}/feature-sets/${fsId}/csv`,
  },
  anomaly: {
    run: (fsId: string, body: Record<string, unknown>) => request<AnomalyResult>(`/feature-sets/${fsId}/anomaly`, { method: "POST", body: json(body) }),
    latest: (fsId: string) => request<AnomalyResult>(`/feature-sets/${fsId}/anomaly/latest`),
    pulses: (fsId: string) => request<{ anomalous: PulseWave[]; normal: PulseWave[] }>(`/feature-sets/${fsId}/pulses`),
  },
  drift: {
    run: (fsId: string, body: Record<string, unknown>) => request<DriftResult>(`/feature-sets/${fsId}/drift`, { method: "POST", body: json(body) }),
    latest: (fsId: string) => request<DriftResult>(`/feature-sets/${fsId}/drift/latest`),
    compensate: (dmId: string, body: Record<string, unknown>) => request<CompensationResult>(`/drift-models/${dmId}/compensate`, { method: "POST", body: json(body) }),
    latestCompensation: (dmId: string) => request<CompensationResult>(`/drift-models/${dmId}/compensation/latest`),
    compareMethods: (dmId: string) => request<{ methods: CompareRow[]; note: string }>(`/drift-models/${dmId}/compensation/compare`),
  },
  comparison: {
    run: (body: { experiment_ids?: string[] | null; weights: Record<string, number> }) => request<Comparison>("/comparison", { method: "POST", body: json(body) }),
    criteria: () => request<{ criteria: Comparison["criteria"]; default_weights: Record<string, number> }>("/comparison/criteria"),
  },
  optimization: {
    run: (body: Record<string, unknown>) => request<Optimization>("/optimization", { method: "POST", body: json(body) }),
    latest: () => request<Optimization | undefined>("/optimization/latest"),
    refs: () => request<ReferencePoint[]>("/reference-points"),
    addRef: (body: Omit<ReferencePoint, "id">) => request<{ id: string }>("/reference-points", { method: "POST", body: json(body) }),
    deleteRef: (id: string) => request<void>(`/reference-points/${id}`, { method: "DELETE" }),
  },
  synthetic: {
    create: (body: Record<string, unknown>) => request<{ experiment_id: string; dataset_id: string; label: string; duration_s: number; template: string }>("/synthetic", { method: "POST", body: json(body) }),
    preview: (id: string) => request<{ t: number[]; v: number[]; tap_times_s: number[]; drift: { t: number[]; factor: number[] }; params: Record<string, unknown> }>(`/synthetic/${id}/preview`),
    evaluate: (id: string) => request<Record<string, Record<string, unknown>>>(`/synthetic/${id}/evaluate`, { method: "POST" }),
  },
  gait: {
    schema: () => request<Record<string, unknown>>("/gait/schema"),
    list: () => request<GaitDataset[]>("/gait/datasets"),
    upload: (file: File, name: string) => { const fd = new FormData(); fd.append("file", file); fd.append("name", name);
      return request<GaitDataset>("/gait/datasets", { method: "POST", body: fd }); },
    remove: (id: string) => request<void>(`/gait/datasets/${id}`, { method: "DELETE" }),
  },
  reports: {
    list: () => request<Report[]>("/reports"),
    create: (body: { title: string; experiment_ids: string[]; sections: string[] }) => request<Report>("/reports", { method: "POST", body: json(body) }),
    get: (id: string) => request<Report>(`/reports/${id}`),
    remove: (id: string) => request<void>(`/reports/${id}`, { method: "DELETE" }),
    downloadUrl: (id: string) => `${API_URL}/reports/${id}/download`,
  },
  jobs: { get: (id: string) => request<Job>(`/jobs/${id}`) },
  settings: {
    get: () => request<{ values: Record<string, unknown>; defaults: Record<string, unknown> }>("/settings"),
    put: (values: Record<string, unknown>) => request<{ values: Record<string, unknown> }>("/settings", { method: "PUT", body: json({ values }) }),
    reset: () => request<{ values: Record<string, unknown> }>("/settings", { method: "DELETE" }),
  },
};

export async function waitForJob(id: string, onProgress?: (j: Job) => void, intervalMs = 600): Promise<Job> {
  for (;;) {
    const j = await api.jobs.get(id);
    onProgress?.(j);
    if (j.status === "done" || j.status === "failed") return j;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}
