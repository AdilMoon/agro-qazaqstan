"""Read-only field activity, restricted to the same ACL as agronomic records."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, literal, select, union_all

from .agronomy import agro_user, field_access
from .agronomy_models import CropSeason, FieldWork
from .db import get_db
from .models import AuditLog, User

router = APIRouter(prefix='/api', tags=['Agronomy'])
ActivityKind = Literal['season', 'work']
ACTIONS = (
    'season.created', 'season.updated', 'season.status_changed',
    'work.created', 'work.updated', 'work.status_changed',
)
CHANGE_FIELDS = {
    'crop', 'variety', 'area_ha', 'sowing_date', 'harvest_date', 'harvest_t', 'notes',
    'kind', 'title', 'planned_date', 'cost_kzt', 'quantity', 'unit', 'assignee_id',
}
STATUSES = {'planned', 'active', 'harvested', 'closed', 'in_progress', 'completed', 'cancelled'}


class ActivityItem(BaseModel):
    id: int
    action: str
    entity_type: ActivityKind
    entity_id: str
    object_code: str
    season_year: int
    actor_name: str | None
    created_at: datetime
    previous_status: str | None
    status: str | None
    changed_fields: list[str]


class ActivityPage(BaseModel):
    items: list[ActivityItem]
    total: int
    next_before_id: int | None
    limit: int


@router.get('/fields/{field_id}/activity', response_model=ActivityPage)
def field_activity(
    field_id: str,
    response: Response,
    year: int | None = Query(None, ge=1950, le=2100),
    kind: ActivityKind | None = None,
    before_id: int | None = Query(None, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user=Depends(agro_user),
    db=Depends(get_db),
):
    field_access(db, field_id, user)
    response.headers['Cache-Control'] = 'private, no-store'
    seasons = select(
        CropSeason.code.label('code'), CropSeason.id.label('entity_id'),
        literal('season').label('kind'), CropSeason.year.label('year'),
    ).where(CropSeason.feature_id == field_id)
    work = select(
        FieldWork.code.label('code'), FieldWork.id.label('entity_id'),
        literal('work').label('kind'), CropSeason.year.label('year'),
    ).join(CropSeason, FieldWork.season_id == CropSeason.id).where(CropSeason.feature_id == field_id)
    entities = union_all(seasons, work).subquery()
    query = (
        select(AuditLog, entities.c.entity_id, entities.c.kind, entities.c.year, User.name)
        .join(entities, AuditLog.object_code == entities.c.code)
        .outerjoin(User, AuditLog.actor_id == User.id)
        .where(
            AuditLog.details['workspace_id'].as_string() == user.workspace_id,
            AuditLog.action.in_(ACTIONS),
            AuditLog.action.like(entities.c.kind + '.%'),
        )
    )
    if year is not None:
        query = query.where(entities.c.year == year)
    if kind is not None:
        query = query.where(entities.c.kind == kind)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    if before_id is not None:
        query = query.where(AuditLog.id < before_id)
    rows = db.execute(query.order_by(AuditLog.id.desc()).limit(limit + 1)).all()
    items = []
    for event, entity_id, entity_type, season_year, actor_name in rows[:limit]:
        # Never expose arbitrary audit details (tokens, private notes, unrelated identifiers).
        details = event.details or {}
        changes = details.get('changed_fields')
        items.append(ActivityItem(
            id=event.id, action=event.action, entity_type=entity_type,
            entity_id=entity_id, object_code=event.object_code, season_year=season_year,
            actor_name=actor_name,
            created_at=event.created_at.replace(tzinfo=timezone.utc),
            previous_status=details.get('previous') if details.get('previous') in STATUSES else None,
            status=details.get('status') if details.get('status') in STATUSES else None,
            changed_fields=sorted({v for v in changes if isinstance(v, str) and v in CHANGE_FIELDS})
            if isinstance(changes, list) else [],
        ))
    return ActivityPage(
        items=items, total=total, limit=limit,
        next_before_id=items[-1].id if len(rows) > limit else None,
    )
