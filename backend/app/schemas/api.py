"""Request and response schemas (Pydantic v2)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _reject_nul(value):
    """PostgreSQL text and JSONB cannot store NUL characters, so they are refused at validation time."""
    if isinstance(value, str) and "\x00" in value:
        raise ValueError("Text must not contain NUL characters.")
    if isinstance(value, dict):
        for k, v in value.items():
            _reject_nul(k)
            _reject_nul(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _reject_nul(v)
    return value


class TextModel(BaseModel):
    """Base for request bodies containing free text."""

    @field_validator("*", mode="after")
    @classmethod
    def _no_nul(cls, v):
        return _reject_nul(v)


class ExperimentCreate(TextModel):
    name: str = Field(min_length=1, max_length=200)
    composition_wt_pct: float | None = Field(default=None, ge=0, le=100)
    sensor_id: str | None = Field(default=None, max_length=100)
    sampling_interval_s: float | None = Field(default=None, gt=0, le=10)
    duration_s: float | None = Field(default=None, gt=0)
    material_notes: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=5000)


class ExperimentUpdate(TextModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    composition_wt_pct: float | None = Field(default=None, ge=0, le=100)
    sensor_id: str | None = Field(default=None, max_length=100)
    sampling_interval_s: float | None = Field(default=None, gt=0, le=10)
    duration_s: float | None = Field(default=None, gt=0)
    material_notes: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=5000)


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    experiment_id: str
    original_filename: str
    file_size: int
    sha256: str
    file_format: str
    status: str
    inspection: dict | None
    column_mapping: dict | None
    analysis_config: dict | None
    created_at: datetime
    is_synthetic: bool = False


class ExperimentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    composition_wt_pct: float | None
    sensor_id: str | None
    sampling_interval_s: float | None
    duration_s: float | None
    material_notes: str | None
    notes: str | None
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime
    datasets: list[DatasetOut] = []
    latest: dict | None = None


class ColumnMapping(TextModel):
    time_column: str
    value_column: str
    force_column: str | None = None
    sampling_interval_s: float | None = Field(default=None, gt=0, le=10)


class AnalysisConfig(BaseModel):
    segment_mode: Literal["first", "single", "concatenate"] = "first"
    segment_index: int = Field(default=0, ge=0)
    window_start_s: float | None = Field(default=None, ge=0)
    window_end_s: float | None = Field(default=None, gt=0)


class FilterStep(BaseModel):
    type: Literal["baseline", "normalize", "moving_average", "median", "lowpass", "highpass", "notch", "mains_subtract"]
    enabled: bool = True
    method: str | None = None
    window_s: float | None = Field(default=None, gt=0)
    window_ms: float | None = Field(default=None, gt=0)
    cutoff_hz: float | None = Field(default=None, gt=0)
    order: int | None = Field(default=None, ge=1, le=10)
    freq_hz: float | None = Field(default=None, gt=0)
    q: float | None = Field(default=None, gt=0)
    harmonics: int | None = Field(default=None, ge=1, le=20)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class SignalRequest(BaseModel):
    steps: list[FilterStep] = []
    start_s: float | None = Field(default=None, ge=0)
    end_s: float | None = Field(default=None, gt=0)
    max_points: int = Field(default=4000, ge=100, le=50000)
    include_raw: bool = True


class SpectrumRequest(BaseModel):
    steps: list[FilterStep] = []
    method: Literal["fft", "welch"] = "welch"
    seconds: float = Field(default=60.0, gt=1, le=3600)
    max_frequency_hz: float | None = None
    segment_seconds: float = Field(default=8.0, gt=0.5, le=120)


class TapParams(BaseModel):
    mode: Literal["auto", "threshold", "periodic"] = "auto"
    polarity: Literal["auto", "positive", "negative"] = "auto"
    threshold_k: float = Field(default=5.0, gt=0, le=50)
    hysteresis_low_k: float = Field(default=2.0, gt=0, le=50)
    prominence_k: float = Field(default=4.0, ge=0, le=50)
    accept_k: float = Field(default=3.0, gt=0, le=50)
    threshold_mode: Literal["adaptive", "global"] = "adaptive"
    adaptive_window_s: float = Field(default=10.0, gt=0.5, le=600)
    min_distance_ms: float | None = Field(default=None, gt=0)
    tap_rate_hz: float | None = Field(default=None, gt=0, le=200)
    max_pulse_ms: float | None = Field(default=None, gt=0)
    edge_guard_s: float = Field(default=0.5, ge=0, le=10)


class TapRunRequest(BaseModel):
    params: TapParams = TapParams()
    preprocessing: list[FilterStep] | None = None


class TapPreviewRequest(TapRunRequest):
    start_s: float = Field(default=0, ge=0)
    end_s: float = Field(default=10, gt=0)


class AnomalyRequest(BaseModel):
    method: Literal["isolation_forest", "lof", "robust_z"] = "isolation_forest"
    contamination: float | Literal["auto"] = 0.01
    n_estimators: int = Field(default=300, ge=50, le=2000)
    n_neighbors: int = Field(default=35, ge=5, le=500)
    z_threshold: float = Field(default=6.0, gt=0, le=50)
    threshold: float | None = None

    @field_validator("contamination")
    @classmethod
    def _cont(cls, v):
        if v != "auto" and not (0 < float(v) <= 0.5):
            raise ValueError("contamination must be 'auto' or in (0, 0.5]")
        return v


class DriftRequest(BaseModel):
    metric: Literal["peak_to_peak_v", "positive_peak_v", "negative_peak_v", "energy_v2s", "area_vs"] = "peak_to_peak_v"
    window_s: float = Field(default=50.0, gt=1, le=3600)
    moving_window_s: float = Field(default=20.0, gt=1, le=3600)


class CompensationRequest(BaseModel):
    method: Literal["model_gain", "moving_reference", "kalman", "robust_normalization"] = "moving_reference"
    model: Literal["linear", "exponential"] | None = None
    calibration_fraction: float = Field(default=0.5, ge=0.2, le=0.9)
    window_s: float = Field(default=30.0, gt=1, le=3600)
    reference: Literal["initial", "calibration_median"] = "initial"


class ComparisonRequest(TextModel):
    experiment_ids: list[str] | None = None
    weights: dict[str, float] = {}


class ReferencePointIn(TextModel):
    composition_wt_pct: float = Field(ge=0, le=100)
    normalized_response: float = Field(ge=0, le=1.5)
    citation: str = Field(min_length=10, max_length=2000)
    notes: str | None = Field(default=None, max_length=5000)


class OptimizationRequest(BaseModel):
    target_metric: Literal["median_peak_to_peak_v", "median_energy_v2s", "median_tap_snr_db", "score"] = "median_peak_to_peak_v"
    use_reference_points: bool = False
    x_min: float = Field(default=0, ge=0)
    x_max: float = Field(default=40, gt=0, le=100)
    xi: float = Field(default=0.01, ge=0, le=1)

    @model_validator(mode="after")
    def _range(self):
        if self.x_min >= self.x_max:
            raise ValueError("x_min must be smaller than x_max.")
        return self


class SyntheticRequest(TextModel):
    name: str = Field(default="Synthetic tapping signal", min_length=1, max_length=200)
    composition_wt_pct: float | None = Field(default=None, ge=0, le=100)
    n_taps: int = Field(default=2000, ge=20, le=50000)
    tap_rate_hz: float = Field(default=8.0, gt=0.1, le=50)
    sampling_interval_s: float = Field(default=0.004, gt=0.00005, le=0.05)
    pulse_amplitude_v: float = Field(default=0.5, gt=0, le=100)
    release_ratio: float = Field(default=0.45, ge=0, le=2)
    pulse_width_ms: float = Field(default=6.0, gt=0.1, le=200)
    noise_std_v: float = Field(default=0.03, ge=0, le=10)
    drift_pct: float = Field(default=-5.0, ge=-90, le=500)
    drift_tau_s: float = Field(default=60.0, gt=0, le=1e6)
    drift_type: Literal["exponential", "linear", "none"] = "exponential"
    interference_freq_hz: float = Field(default=50.0, gt=0, le=1e5)
    interference_amp_v: float = Field(default=0.03, ge=0, le=10)
    gain_variation_pct: float = Field(default=3.0, ge=0, le=100)
    timing_jitter_ms: float = Field(default=2.0, ge=0, le=100)
    anomaly_probability: float = Field(default=0.005, ge=0, le=0.5)
    anomaly_amplitude_v: float = Field(default=2.5, ge=0, le=100)
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    template_experiment_id: str | None = None

    MAX_SAMPLES: ClassVar[int] = 5_000_000

    @model_validator(mode="after")
    def _size(self):
        n = (self.n_taps + 1) / self.tap_rate_hz / self.sampling_interval_s
        if n > self.MAX_SAMPLES:
            raise ValueError(f"These settings would generate about {n:,.0f} samples; the limit is {self.MAX_SAMPLES:,}. "
                             "Use fewer taps, a higher tap rate or a longer sampling interval.")
        return self


class ReportRequest(TextModel):
    title: str = Field(default="Smart Insole Sensor Characterisation Report", max_length=300)
    experiment_ids: list[str] = Field(min_length=1)
    sections: list[Literal["experiment", "data_quality", "signal", "taps", "anomaly", "drift", "compensation",
                           "comparison", "limitations", "conclusions"]] = [
        "experiment", "data_quality", "signal", "taps", "anomaly", "drift", "compensation", "comparison", "limitations", "conclusions"]


class SettingsIn(TextModel):
    values: dict[str, Any]


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    job_type: str
    status: str
    experiment_id: str | None
    dataset_id: str | None
    progress: float
    message: str | None
    error: str | None
    result: dict | None
    created_at: datetime
    finished_at: datetime | None
