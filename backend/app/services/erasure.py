"""Permanent deletion of a dataset with everything derived from it.

Archiving hides a dataset; erasing removes its files, versions, profiles and
analyses for good. Analyses of *other* datasets that used one of its versions as
a reference contain statistics about it, so they have to go as well. The audit
log keeps who erased which dataset and when, but nothing about its content.
"""

from __future__ import annotations

import logging

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.orm import Session

from .. import storage
from ..errors import conflict
from ..models import Analysis, AnalysisKind, Dataset, DatasetVersion, Job, LineageLink, RunStatus
from ..schemas import ErasurePreview
from ..security import Caller
from .common import audit

log = logging.getLogger("datasentinel.erasure")


def _concerned(dataset: Dataset):  # type: ignore[no-untyped-def]
    mine = select(DatasetVersion.id).where(DatasetVersion.dataset_id == dataset.id)
    return mine, or_(Analysis.dataset_version_id.in_(mine), Analysis.reference_version_id.in_(mine))


def preview(session: Session, dataset: Dataset) -> ErasurePreview:
    mine, concerned = _concerned(dataset)
    judged = Analysis.kind != AnalysisKind.PROFILE
    own = Analysis.dataset_version_id.in_(mine)
    analyses, others = session.execute(
        select(func.count().filter(own, judged), func.count().filter(~own, judged)).where(concerned)
    ).one()
    versions, size = session.execute(
        select(func.count(), func.coalesce(func.sum(DatasetVersion.size_bytes), 0)).where(
            DatasetVersion.dataset_id == dataset.id
        )
    ).one()
    return ErasurePreview(
        name=dataset.name, versions=versions, size_bytes=int(size), analyses=analyses, analyses_of_other_datasets=others
    )


def erase(session: Session, caller: Caller, dataset: Dataset, confirm: str) -> ErasurePreview:
    """``dataset`` must be locked, so that no upload can slip in between."""
    if confirm.strip() != dataset.name:
        raise conflict("The confirmation does not match the dataset's name.")
    mine, concerned = _concerned(dataset)
    ids = select(Analysis.id).where(concerned)
    busy = session.scalars(
        select(Job.status).where(Job.analysis_id.in_(ids), Job.status == RunStatus.RUNNING).with_for_update()
    ).all()
    if busy:
        raise conflict("An analysis that uses this dataset is running. Wait for it or cancel it, then try again.")
    summary = preview(session, dataset)
    keys = list(session.scalars(select(DatasetVersion.storage_key).where(DatasetVersion.dataset_id == dataset.id)))

    session.execute(text("SET LOCAL datasentinel.erase = 'on'"))
    session.execute(delete(Job).where(Job.analysis_id.in_(ids)))
    session.execute(delete(Analysis).where(concerned))
    session.execute(delete(LineageLink).where(LineageLink.dataset_version_id.in_(mine)))
    session.execute(update(Dataset).where(Dataset.baseline_version_id.in_(mine)).values(baseline_version_id=None))
    session.execute(delete(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id))
    session.execute(delete(Dataset).where(Dataset.id == dataset.id))
    audit(
        session, caller, "dataset.erased", "dataset", dataset.id,
        f"Erased '{dataset.name}' for good: {summary.versions} versions and "
        f"{summary.analyses + summary.analyses_of_other_datasets} analyses.",
    )  # fmt: skip
    session.commit()
    # Files go last: if this fails, nothing points at them any more and `python -m app.cleanup` finds them.
    for key in keys:
        folder = storage.root() / key
        storage.remove(folder)
        if folder.exists():
            log.error("file could not be erased; run python -m app.cleanup", extra={"storage_key": key})
    return summary
