from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Dataset, DriftModel, Experiment, TapFeatureSet


def get_experiment_or_404(experiment_id: str, db: Session = Depends(get_db)) -> Experiment:
    exp = db.get(Experiment, experiment_id)
    if not exp:
        raise HTTPException(404, "Experiment not found.")
    return exp


def get_dataset_or_404(dataset_id: str, db: Session = Depends(get_db)) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, "Dataset not found.")
    return ds


def require_ready(ds: Dataset) -> None:
    if ds.status != "ready":
        raise HTTPException(409, "Dataset is not ready: confirm the column mapping first.")


def get_feature_set_or_404(feature_set_id: str, db: Session = Depends(get_db)) -> TapFeatureSet:
    fs = db.get(TapFeatureSet, feature_set_id)
    if not fs:
        raise HTTPException(404, "Feature set not found.")
    return fs


def get_drift_or_404(drift_model_id: str, db: Session = Depends(get_db)) -> DriftModel:
    dm = db.get(DriftModel, drift_model_id)
    if not dm:
        raise HTTPException(404, "Drift model not found.")
    return dm
