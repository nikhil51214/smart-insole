from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_experiment_or_404
from app.database.session import get_db
from app.models import Experiment
from app.schemas.api import ExperimentCreate, ExperimentOut, ExperimentUpdate, JobOut
from app.services import signals
from app.services.jobs import create_job, run_job
from app.services.pipeline import run_full_analysis
from app.services.summaries import latest_results, primary_dataset

router = APIRouter(prefix="/experiments", tags=["experiments"])


def _out(db: Session, exp: Experiment) -> ExperimentOut:
    o = ExperimentOut.model_validate(exp)
    for d in o.datasets:
        d.is_synthetic = exp.is_synthetic
    o.latest = latest_results(db, exp)
    return o


@router.get("", response_model=list[ExperimentOut])
def list_experiments(db: Session = Depends(get_db), include_synthetic: bool = True):
    q = select(Experiment).order_by(Experiment.created_at.desc())
    if not include_synthetic:
        q = q.where(Experiment.is_synthetic.is_(False))
    return [_out(db, e) for e in db.scalars(q).all()]


@router.post("", response_model=ExperimentOut, status_code=201)
def create_experiment(body: ExperimentCreate, db: Session = Depends(get_db)):
    exp = Experiment(**body.model_dump())
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return _out(db, exp)


@router.get("/{experiment_id}", response_model=ExperimentOut)
def get_experiment(exp: Experiment = Depends(get_experiment_or_404), db: Session = Depends(get_db)):
    return _out(db, exp)


@router.patch("/{experiment_id}", response_model=ExperimentOut)
def update_experiment(body: ExperimentUpdate, exp: Experiment = Depends(get_experiment_or_404), db: Session = Depends(get_db)):
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(exp, k, v)
    db.commit()
    db.refresh(exp)
    return _out(db, exp)


@router.delete("/{experiment_id}", status_code=204)
def delete_experiment(exp: Experiment = Depends(get_experiment_or_404), db: Session = Depends(get_db)):
    paths = [Path(d.stored_path) for d in exp.datasets]
    ids = [d.id for d in exp.datasets]
    db.delete(exp)
    db.commit()
    for p, i in zip(paths, ids):
        p.unlink(missing_ok=True)
        signals.invalidate(i)
    for folder in {p.parent for p in paths}:
        try:
            folder.rmdir()  # only succeeds when the experiment's upload folder is now empty
        except OSError:
            pass


@router.post("/{experiment_id}/analyze", response_model=JobOut, status_code=202)
def analyze_experiment(background: BackgroundTasks, exp: Experiment = Depends(get_experiment_or_404), db: Session = Depends(get_db)):
    ds = primary_dataset(exp)
    if not ds or ds.status != "ready":
        raise HTTPException(409, "Upload a dataset and confirm its column mapping before analysing.")
    job = create_job(db, "full_analysis", experiment_id=exp.id, dataset_id=ds.id)
    dataset_id = ds.id

    def work(db2, job2, progress):
        from app.models import Dataset
        return run_full_analysis(db2, db2.get(Dataset, dataset_id), progress)

    background.add_task(run_job, job.id, work)
    return job
