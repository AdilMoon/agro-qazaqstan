"""Atomic rescheduling of planned field work within the active workspace."""
from datetime import date, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from .agronomy import agro_user, check_revision, editable, log, season_access, work_query
from .agronomy_models import FieldWork
from .agronomy_schemas import StrictModel
from .db import get_db, now

router = APIRouter(prefix='/api/agronomy/work', tags=['Agronomy'])


class SelectedWork(StrictModel):
    id: str = Field(min_length=1, max_length=36)
    expected_revision: int = Field(ge=1)


class RescheduleInput(StrictModel):
    items: list[SelectedWork] = Field(min_length=1, max_length=100)
    days: int = Field(ge=-365, le=365, strict=True)
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode='after')
    def valid_selection(self):
        if self.days == 0:
            raise ValueError('Choose a non-zero day offset')
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError('Each work item must appear only once')
        return self


class RescheduledItem(BaseModel):
    id: str
    previous_date: date
    planned_date: date
    revision: int


class RescheduleResult(BaseModel):
    batch_id: str
    count: int
    items: list[RescheduledItem]


def apply_reschedule(db, user, body: RescheduleInput):
    expected = {item.id: item.expected_revision for item in body.items}
    work = list(db.scalars(work_query(user).where(FieldWork.id.in_(expected))))
    if len(work) != len(expected):
        raise HTTPException(404, 'One or more work items are unavailable in this workspace')
    # Existing single-item edits and season transitions use the same season locks.
    # A stable order prevents opposite-order batches from deadlocking each other.
    seasons = {}
    for sid in sorted({row.season_id for row in work}):
        season, _, _ = season_access(db, sid, user, write=True)
        editable(season)
        seasons[sid] = season
    prepared = []
    for row in work:
        db.refresh(row)  # Re-read after acquiring the season lock.
        check_revision(row, expected[row.id])
        if row.status != 'planned':
            raise HTTPException(409, 'Only planned work can be rescheduled')
        target = row.planned_date + timedelta(days=body.days)
        if not seasons[row.season_id].year - 1 <= target.year <= seasons[row.season_id].year + 1:
            raise HTTPException(422, 'Rescheduled date is outside the season window')
        prepared.append((row, target))
    # No business data or audit entries are changed until every item is valid.
    batch_id = str(uuid4())
    items = []
    for row, target in prepared:
        previous = row.planned_date
        row.planned_date = target
        row.revision += 1
        row.updated_at = now()
        log(db, user, 'work.updated', row, changed_fields=['planned_date'], batch_id=batch_id,
            previous_date=previous.isoformat(), planned_date=target.isoformat(), reason=body.reason)
        items.append(RescheduledItem(id=row.id, previous_date=previous, planned_date=target, revision=row.revision))
    db.flush()
    by_id = {item.id: item for item in items}
    return RescheduleResult(batch_id=batch_id, count=len(items), items=[by_id[item.id] for item in body.items])


@router.post('/reschedule', response_model=RescheduleResult)
def reschedule(body: RescheduleInput, user=Depends(agro_user), db=Depends(get_db)):
    result = apply_reschedule(db, user, body)
    db.commit()
    return result
