export type Num = number | null;

export interface Inspection {
  metadata?: Record<string, string>;
  n_rows?: number;
  time_column?: string | null;
  value_column?: string | null;
  force_column?: string | null;
  needs_mapping?: boolean;
  warnings: string[];
  checks?: Record<string, number | boolean>;
  segments?: { index: number; n_samples: number; t_start: number; t_end: number; duration_s: Num; duplicate_timestamps: number; dt_used: Num }[];
  sampling_interval_s?: Num;
  sampling_interval_source?: string;
  sampling_frequency_hz?: Num;
  outliers?: { row: number; time: number; value: number; robust_z: number }[];
  value_stats?: Record<string, number>;
  column_guess?: { columns: { name: string; numeric_fraction: number; name_suggests: string | null }[]; confidence: number };
  has_force_reference?: boolean;
  error?: string;
}

export interface AnalysisConfig { segment_mode: "first" | "single" | "concatenate"; segment_index: number; window_start_s: Num; window_end_s: Num }
export interface ColumnMapping { time_column: string; value_column: string; force_column?: string | null; sampling_interval_s?: Num }

export interface Dataset {
  id: string; experiment_id: string; original_filename: string; file_size: number; sha256: string; file_format: string;
  status: "uploaded" | "needs_mapping" | "ready" | "error"; inspection: Inspection | null; column_mapping: ColumnMapping | null;
  analysis_config: AnalysisConfig | null; created_at: string; is_synthetic: boolean;
}

export interface LatestResults {
  dataset_id: string; feature_set_id?: string; n_taps?: number; analysed_at?: string; median_vpp_v?: Num; median_tap_snr_db?: Num;
  detection_ratio?: Num; detection_mode?: string; spectral_snr_db?: Num; anomaly_result_id?: string | null; anomaly_fraction?: Num;
  drift_model_id?: string | null; drift_pct?: Num; stability_label?: string | null; compensation_result_id?: string | null;
  compensation_improves?: boolean | null; robust_anomaly_rate?: Num; vpp_to_noise_floor_ratio?: Num; noise_dominated?: boolean | null;
  sampling_interval_ms?: Num;
}

export interface Experiment {
  id: string; name: string; composition_wt_pct: Num; sensor_id: string | null; sampling_interval_s: Num; duration_s: Num;
  material_notes: string | null; notes: string | null; is_synthetic: boolean; created_at: string; updated_at: string;
  datasets: Dataset[]; latest: LatestResults | null;
}

export interface FilterStep { type: "baseline" | "normalize" | "moving_average" | "median" | "lowpass" | "highpass" | "notch" | "mains_subtract"; enabled?: boolean;
  method?: string; window_s?: number; window_ms?: number; cutoff_hz?: number; order?: number; freq_hz?: number; q?: number; harmonics?: number }

export interface XY { t: number[]; v: number[] }
export interface SignalView { dt: number; fs: number; duration_s: number; joins_s: number[]; provenance: string[]; applied_steps: string[];
  range: [number, number]; decimated: boolean; processed: XY; raw?: XY; stats: Record<string, number> }

export interface SnrBlock { snr_db: Num; sir_db: Num; signal_power_v2: number; noise_power_v2: number; interference_power_v2: number }
export interface Spectrum { method: string; unit: string; fs: number; raw: { f: number[]; a: number[] }; processed: { f: number[]; a: number[] };
  tap_frequency_hz: Num; mains_frequency_hz: number; snr: { raw: SnrBlock; processed: SnrBlock; definition: string }; applied_steps: string[] }

export interface TapParams { mode: "auto" | "threshold" | "periodic"; polarity: "auto" | "positive" | "negative"; threshold_k: number; hysteresis_low_k: number;
  prominence_k: number; accept_k: number; threshold_mode: "adaptive" | "global"; adaptive_window_s: number; min_distance_ms?: number | null;
  tap_rate_hz?: number | null; max_pulse_ms?: number | null; edge_guard_s: number }

export interface TapFeature { tap_index: number; t_peak_s: number; positive_peak_v: number; negative_peak_v: number; peak_to_peak_v: number;
  rise_time_ms: Num; pulse_width_ms: Num; pulse_duration_ms: number; energy_v2s: number; area_vs: number; pos_neg_ratio: Num;
  local_baseline_v: number; noise_rms_v: number; snr_db: Num }

export interface TapSummary { amplitude_diagnostics?: { warnings?: string[]; [k: string]: unknown }; n_taps: number; polarity: string; detection_mode: string; rejected_cycles: number; tap_rate_hz_estimated: Num;
  expected_taps?: number; detection_ratio?: Num; median_interval_ms?: number; interval_cv?: number; long_gaps?: number; median_vpp_v?: number;
  median_tap_snr_db?: number; fraction_taps_snr_above_10db?: number; median_pulse_width_ms?: number; samples_per_pulse_width?: number;
  resolution_warning?: string; preprocessing?: string[]; provenance?: string[]; joins_s?: number[]; spectral?: { raw: SnrBlock } }

export interface FeatureSet { id: string; dataset_id: string; params: Record<string, unknown>; n_taps: number; summary: TapSummary; created_at: string;
  features?: TapFeature[]; feature_definitions: Record<string, string> }

export interface TapPreview { signal: XY; peaks: XY; taps: TapFeature[]; threshold: XY; summary: TapSummary; params_used: Record<string, unknown> }

export interface AnomalyTap { tap_index: number; t_peak_s: number; score: number; category: string; drivers: { feature: string; robust_z: number }[]; peak_to_peak_v: number }
export interface AnomalyResult { id: string; feature_set_id: string; method: string; params: Record<string, unknown>; threshold: number; n_anomalies: number;
  scores: number[]; flags: boolean[]; t: number[]; features: Record<string, Num[]>; created_at: string;
  report: { score_label: string; default_threshold: number; n_taps: number; anomaly_fraction: number; categories: Record<string, number>;
    possible_causes: Record<string, string>; caution: string; features_used: string[]; features_excluded_quantised: string[]; top_anomalies: AnomalyTap[]; robust_z_rate?: number; fraction_set_by_contamination?: boolean; rate_note?: string; local_window_s?: number | null } }
export interface PulseWave { tap_index: number; t_peak_s: number; t_ms: number[]; v: number[] }

export interface ModelFit { params: number[]; k: number; rmse: number; r2: number; aic: number; bic: number; residual_lag1_autocorr: number }
export interface DriftResult { id: string; feature_set_id: string; metric: string; model_type: string; created_at: string;
  params: { initial_amplitude: number; final_amplitude_in_window: number; drift_pct_in_window: Num; stabilized_amplitude?: Num; tau_s?: number; A?: number;
    direction?: string; asymptotic_change_pct?: Num; tau_identifiable?: boolean; tau_warning?: string; time_to_within_2pct_s?: number;
    ci95: Record<string, [number, number]>; bootstrap: { method: string; block_length_taps: number; n_resamples: number } };
  fit_stats: Record<string, ModelFit>;
  analysis: { moving_window: { t: number[]; median: Num[]; mean: Num[]; robust_std: Num[]; window_s: number };
    window_change: { pct: Num; ci95?: [number, number]; first_median?: number; last_median?: number; window_s: number };
    trend_slope: { slope_pct_per_100s: Num; ci95_pct_per_100s?: [number, number] };
    stability: { label: string; explanation: string }; limitation: string; has_force_reference: boolean;
    baseline_drift?: { moving_window: { t: number[]; median: Num[] }; slope_v_per_s: Num; total_change_v: Num };
    fit: { selected_model: string; selection_rule: string; effective_sample_size: number; duration_s: number; n_taps: number };
    joins_s: number[]; join_warning?: string; amplitude_warnings?: string[]; analysed_segment_s?: [number, number]; change_across_join?: { pct: Num } };
  series: XY; curves: Record<string, XY> }

export interface VarBlock { cv_pct: Num; robust_cv_pct: Num; tap_to_tap_cv_pct: Num; first_last_pct: Num; slope_pct_per_100s: Num }
export interface CompensationResult { id: string; drift_model_id: string; method: string; params: Record<string, unknown>; created_at: string;
  metrics: { full_recording: { before: VarBlock; after: VarBlock; n_taps: number }; held_out: { before: VarBlock; after: VarBlock; n_taps: number };
    held_out_starts_at_s: number; drift_trend_reduction_pct_held_out: Num; tap_to_tap_variability_ratio_held_out: Num; improves_stability: boolean | null; held_out_drift_significant?: boolean; validation_level?: string;
    verdict: string; info: Record<string, unknown> & { note?: string; assumption_warning?: string }; limitation?: string };
  series: { t: number[]; raw: number[]; compensated: number[]; trend: number[]; gain: number[]; held_out_start_s: number } }

export interface CompareRow { method: string; model: string | null; drift_reduction_pct?: Num; tap_to_tap_ratio?: Num; improves_stability?: boolean | null;
  held_out_slope_before?: Num; held_out_slope_after?: Num; error?: string }

export interface ComparisonRow { experiment_id: string; name: string; composition_wt_pct: Num; is_synthetic: boolean; rank: number; score: number;
  metrics: Record<string, Num | string>; normalized: Record<string, Num>; contributions: Record<string, Num>; detection_ratio?: Num; joins_s?: number[] }
export interface Comparison { id: string; weights: Record<string, number>; ranking: ComparisonRow[]; methodology: string; caution: string; warnings?: string[]; unranked?: (ComparisonRow & { reason: string })[];
  criteria: Record<string, { metric: string; higher_is_better: boolean; description: string }> }

export interface Optimization { id: string; target_metric: string; grid: number[]; mean: number[]; std: number[]; lower95: number[]; upper95: number[];
  expected_improvement: number[]; information_gain: number[]; observations: { x: number; y: number; source: string }[];
  suggested_next_composition_wt_pct: number; suggestion_rule: string; max_information_gain_composition_wt_pct: number;
  predicted_best_composition_wt_pct: number; kernel: string; normalized_scale: boolean; n_experimental_points: number; n_reference_points: number;
  limitation: string }
export interface ReferencePoint { id: string; composition_wt_pct: number; normalized_response: number; citation: string; notes: string | null }

export interface Job { id: string; job_type: string; status: "queued" | "running" | "done" | "failed"; progress: number; message: string | null;
  error: string | null; result: Record<string, unknown> | null; created_at: string; finished_at: string | null }

export interface Overview { totals: { experiments: number; synthetic_experiments: number; recordings: number; detected_taps: number; synthetic_taps?: number; analysed_experiments: number };
  averages: { signal_strength_vpp_v: Num; noise_rms_v: Num; abs_drift_pct: Num; stability_score_pct: Num; stability_score_definition: string };
  experiments: (LatestResults & { id: string; name: string; composition_wt_pct: Num; is_synthetic: boolean; created_at: string; n_datasets: number })[];
  anomalies: { name: string; composition_wt_pct: Num; n_anomalies: number; fraction: number; robust_z_rate?: Num; fraction_set_by_contamination?: boolean; categories: Record<string, number> }[] }

export interface Report { id: string; title: string; experiment_ids: string[]; sections: string[]; status: string; error: string | null; created_at: string; download_ready: boolean }
export interface GaitDataset { id: string; name: string; original_filename: string; created_at: string;
  validation: { columns: string[]; sensor_channels: string[]; label_columns: string[]; imu_columns: string[]; force_columns: string[]; n_rows: number;
    sampling_hz: Num; issues: string[]; ready_for_model_development: boolean; status: string } }
