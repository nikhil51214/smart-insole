"""SQLAlchemy ORM models. Large signals stay on disk; the database stores metadata and results."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)


class Experiment(TimestampMixin, Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    composition_wt_pct: Mapped[float | None] = mapped_column(Float)
    sensor_id: Mapped[str | None] = mapped_column(String(100))
    sampling_interval_s: Mapped[float | None] = mapped_column(Float)
    duration_s: Mapped[float | None] = mapped_column(Float)
    material_notes: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    datasets: Mapped[list["Dataset"]] = relationship(back_populates="experiment", cascade="all, delete-orphan", order_by="Dataset.created_at")


class Dataset(TimestampMixin, Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(500))
    file_size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    file_format: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(30), default="uploaded")  # uploaded | needs_mapping | ready | error
    inspection: Mapped[dict | None] = mapped_column(JSON)
    column_mapping: Mapped[dict | None] = mapped_column(JSON)
    analysis_config: Mapped[dict | None] = mapped_column(JSON)
    synthetic_truth: Mapped[dict | None] = mapped_column(JSON)
    experiment: Mapped[Experiment] = relationship(back_populates="datasets")
    feature_sets: Mapped[list["TapFeatureSet"]] = relationship(back_populates="dataset", cascade="all, delete-orphan")


class ProcessingJob(TimestampMixin, Base):
    __tablename__ = "processing_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    job_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | running | done | failed
    experiment_id: Mapped[str | None] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    params: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TapFeatureSet(TimestampMixin, Base):
    __tablename__ = "tap_feature_sets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    params: Mapped[dict] = mapped_column(JSON)
    n_taps: Mapped[int] = mapped_column(Integer)
    summary: Mapped[dict] = mapped_column(JSON)
    dataset: Mapped[Dataset] = relationship(back_populates="feature_sets")
    features: Mapped[list["TapFeature"]] = relationship(back_populates="feature_set", cascade="all, delete-orphan", order_by="TapFeature.tap_index")


class TapFeature(Base):
    __tablename__ = "tap_features"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feature_set_id: Mapped[str] = mapped_column(ForeignKey("tap_feature_sets.id", ondelete="CASCADE"), index=True)
    tap_index: Mapped[int] = mapped_column(Integer)
    t_peak_s: Mapped[float] = mapped_column(Float)
    positive_peak_v: Mapped[float] = mapped_column(Float)
    negative_peak_v: Mapped[float] = mapped_column(Float)
    peak_to_peak_v: Mapped[float] = mapped_column(Float)
    rise_time_ms: Mapped[float | None] = mapped_column(Float)
    pulse_width_ms: Mapped[float | None] = mapped_column(Float)
    pulse_duration_ms: Mapped[float | None] = mapped_column(Float)
    energy_v2s: Mapped[float] = mapped_column(Float)
    area_vs: Mapped[float] = mapped_column(Float)
    pos_neg_ratio: Mapped[float | None] = mapped_column(Float)
    local_baseline_v: Mapped[float] = mapped_column(Float)
    noise_rms_v: Mapped[float] = mapped_column(Float)
    snr_db: Mapped[float | None] = mapped_column(Float)
    feature_set: Mapped[TapFeatureSet] = relationship(back_populates="features")


class AnomalyResult(TimestampMixin, Base):
    __tablename__ = "anomaly_results"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    feature_set_id: Mapped[str] = mapped_column(ForeignKey("tap_feature_sets.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSON)
    n_anomalies: Mapped[int] = mapped_column(Integer)
    threshold: Mapped[float] = mapped_column(Float)
    scores: Mapped[list] = mapped_column(JSON)
    flags: Mapped[list] = mapped_column(JSON)
    report: Mapped[dict] = mapped_column(JSON)


class DriftModel(TimestampMixin, Base):
    __tablename__ = "drift_models"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    feature_set_id: Mapped[str] = mapped_column(ForeignKey("tap_feature_sets.id", ondelete="CASCADE"), index=True)
    metric: Mapped[str] = mapped_column(String(40))
    model_type: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSON)
    fit_stats: Mapped[dict] = mapped_column(JSON)
    analysis: Mapped[dict] = mapped_column(JSON)


class CompensationResult(TimestampMixin, Base):
    __tablename__ = "compensation_results"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    drift_model_id: Mapped[str] = mapped_column(ForeignKey("drift_models.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSON)
    metrics: Mapped[dict] = mapped_column(JSON)
    series: Mapped[dict] = mapped_column(JSON)


class MaterialComparison(TimestampMixin, Base):
    __tablename__ = "material_comparisons"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    experiment_ids: Mapped[list] = mapped_column(JSON)
    weights: Mapped[dict] = mapped_column(JSON)
    results: Mapped[dict] = mapped_column(JSON)


class ReferencePoint(TimestampMixin, Base):
    """Published reference data for optimisation. A citation is mandatory."""
    __tablename__ = "reference_points"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    composition_wt_pct: Mapped[float] = mapped_column(Float)
    normalized_response: Mapped[float] = mapped_column(Float)
    citation: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)


class OptimizationRecommendation(TimestampMixin, Base):
    __tablename__ = "optimization_recommendations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    target_metric: Mapped[str] = mapped_column(String(60))
    inputs: Mapped[dict] = mapped_column(JSON)
    results: Mapped[dict] = mapped_column(JSON)


class Report(TimestampMixin, Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(300))
    experiment_ids: Mapped[list] = mapped_column(JSON)
    sections: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    file_path: Mapped[str | None] = mapped_column(String(500))
    error: Mapped[str | None] = mapped_column(Text)


class GaitDataset(TimestampMixin, Base):
    __tablename__ = "gait_datasets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    original_filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(500))
    validation: Mapped[dict] = mapped_column(JSON)


class AppSetting(TimestampMixin, Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
