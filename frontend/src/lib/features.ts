/** Plain names and units for per-tap features, used wherever a feature is shown instead of its column name. */
export const FEATURE_LABELS: Record<string, { name: string; unit?: string; short: string }> = {
  tap_index: { name: "Tap", short: "Tap" },
  t_peak_s: { name: "Peak time", unit: "s", short: "Time (s)" },
  positive_peak_v: { name: "Positive peak", unit: "V", short: "Positive peak (V)" },
  negative_peak_v: { name: "Negative peak", unit: "V", short: "Negative peak (V)" },
  peak_to_peak_v: { name: "Peak-to-peak", unit: "V", short: "Peak-to-peak (V)" },
  rise_time_ms: { name: "Rise time", unit: "ms", short: "Rise (ms)" },
  pulse_width_ms: { name: "Pulse width (FWHM)", unit: "ms", short: "Width (ms)" },
  pulse_duration_ms: { name: "Pulse duration", unit: "ms", short: "Duration (ms)" },
  energy_v2s: { name: "Pulse energy", unit: "V²·s", short: "Energy (V²·s)" },
  area_vs: { name: "Pulse area", unit: "V·s", short: "Area (V·s)" },
  pos_neg_ratio: { name: "Positive / negative ratio", short: "Pos/neg ratio" },
  local_baseline_v: { name: "Local baseline", unit: "V", short: "Baseline (V)" },
  noise_rms_v: { name: "Local noise RMS", unit: "V", short: "Noise (mV)" },
  snr_db: { name: "Tap SNR", unit: "dB", short: "SNR (dB)" },
};
export const featureName = (k: string) => FEATURE_LABELS[k]?.name ?? k.replace(/_/g, " ");
export const featureAxis = (k: string) => (FEATURE_LABELS[k]?.unit ? `${featureName(k)} (${FEATURE_LABELS[k].unit})` : featureName(k));
