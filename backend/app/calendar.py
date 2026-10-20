"""Workspace-scoped operational calendar and bounded spreadsheet-safe CSV export."""
import csv
import io
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select, func, or_, and_
from .auth import roles
from .db import get_db
from .models import Feature, Layer, User
from .agronomy_models import CropSeason, FieldWork
from .agronomy_schemas import WorkRead, WorkKind
from .agronomy import work_json
from .services import layer_visibility

router = APIRouter(prefix='/api/agronomy', tags=['Agronomy'])
EXPORT_LIMIT = 5000
OPEN_STATUSES = ('planned', 'in_progress')
WorkStatus = Literal['planned', 'in_progress', 'completed', 'cancelled']


class CalendarFilters(BaseModel):
    year: int
    month: int | None
    day: int | None
    q: str
    status: WorkStatus | None
    kind: WorkKind | None
    assignee_id: str | None
    overdue: bool


class CalendarItem(WorkRead):
    field_id: str
    field_name: str
    layer_name: str
    season_year: int
    crop: str
    assignee_name: str | None
    is_overdue: bool
    can_edit: bool


class CalendarPage(BaseModel):
    items: list[CalendarItem]
    total: int
    offset: int
    limit: int
    as_of: date
    counts: dict[str, int]
    cost_kzt: str
    days: dict[str, int]


def filters(
    year: int = Query(..., ge=1950, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    day: int | None = Query(None, ge=1, le=31),
    q: str = Query('', max_length=150),
    status: WorkStatus | None = None,
    kind: WorkKind | None = None,
    assignee_id: str | None = Query(None, max_length=36),
    overdue: bool = False,
):
    if day:
        if not month: raise HTTPException(422, 'A month is required when selecting a day')
        try: date(year, month, day)
        except ValueError: raise HTTPException(422, 'Invalid calendar date')
    return CalendarFilters(year=year, month=month, day=day, q=q.strip(), status=status,
        kind=kind, assignee_id=assignee_id, overdue=overdue)


def calendar_query(user, f, today):
    """All filters run in SQL before counting, ordering, pagination or export."""
    start = date(f.year, f.month or 1, 1)
    end = date(f.year + 1, 1, 1) if f.month in (None, 12) else date(f.year, f.month + 1, 1)
    query = select(FieldWork, CropSeason.year, CropSeason.crop, CropSeason.status,
        Feature.id, Feature.properties['name'].as_string().label('field_name'),
        Layer.name.label('layer_name'), Layer.owner_id, User.name.label('assignee_name')).select_from(FieldWork).join(
        CropSeason, FieldWork.season_id == CropSeason.id).join(
        Feature, CropSeason.feature_id == Feature.id).join(
        Layer, Feature.layer_id == Layer.id).outerjoin(User, FieldWork.assignee_id == User.id).where(
        Layer.workspace_id == user.workspace_id, layer_visibility(user),
        FieldWork.planned_date >= start, FieldWork.planned_date < end)
    if f.day: query = query.where(FieldWork.planned_date == date(f.year, f.month, f.day))
    if f.q:
        escaped = f.q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        pattern = '%' + escaped + '%'
        query = query.where(or_(
            FieldWork.title.ilike(pattern, escape='\\'),
            Feature.properties['name'].as_string().ilike(pattern, escape='\\'),
            Layer.name.ilike(pattern, escape='\\')))
    if f.status: query = query.where(FieldWork.status == f.status)
    if f.kind: query = query.where(FieldWork.kind == f.kind)
    if f.assignee_id: query = query.where(FieldWork.assignee_id == f.assignee_id)
    if f.overdue:
        query = query.where(FieldWork.status.in_(OPEN_STATUSES), FieldWork.planned_date < today)
    return query


def calendar_item(row, user, today):
    work, season_year, crop, season_status, field_id, field_name, layer_name, owner_id, assignee_name = row
    editable = user.role == 'ADM' or (
        getattr(user, 'workspace_role', None) in ('owner', 'manager', 'editor') and
        (owner_id == user.id or user.workspace_role in ('owner', 'manager')))
    return dict(**work_json(work), field_id=field_id,
        field_name=str(field_name or layer_name), layer_name=layer_name,
        season_year=season_year, crop=crop, assignee_name=assignee_name,
        is_overdue=work.status in OPEN_STATUSES and work.planned_date < today,
        can_edit=editable and season_status in ('planned', 'active') and work.status in OPEN_STATUSES)


@router.get('/calendar', response_model=CalendarPage)
def calendar(f: CalendarFilters = Depends(filters), offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200), user=Depends(roles('ADM', 'ANL', 'FRM')), db=Depends(get_db)):
    today = date.today()
    query = calendar_query(user, f, today)
    base = query.with_only_columns(FieldWork.id, FieldWork.status, FieldWork.planned_date, FieldWork.cost_kzt).subquery()
    counts = {key: 0 for key in (*OPEN_STATUSES, 'completed', 'cancelled')}
    counts.update(dict(db.execute(select(base.c.status, func.count()).group_by(base.c.status)).all()))
    counts['overdue'] = db.scalar(select(func.count()).select_from(base).where(
        and_(base.c.status.in_(OPEN_STATUSES), base.c.planned_date < today)))
    total = sum(counts[k] for k in (*OPEN_STATUSES, 'completed', 'cancelled'))
    # Cancelled planned amounts are excluded from the displayed cost.
    cost = db.scalar(select(func.coalesce(func.sum(base.c.cost_kzt), 0)).where(base.c.status != 'cancelled'))
    # Month markers use the same filters except the selected day, and include every page.
    days_base = calendar_query(user, f.model_copy(update={'day': None}), today).with_only_columns(FieldWork.planned_date).subquery()
    days = {str(day): count for day, count in db.execute(select(days_base.c.planned_date, func.count()).group_by(days_base.c.planned_date))}
    rows = db.execute(query.order_by(FieldWork.planned_date, FieldWork.id).offset(offset).limit(limit))
    return dict(items=[calendar_item(row, user, today) for row in rows], total=total, offset=offset,
        limit=limit, as_of=today, counts=counts, cost_kzt=str(cost), days=days)


def spreadsheet_cell(value):
    text = '' if value is None else str(value)
    # Also guard whitespace-prefixed formulas; CSV quoting alone does not prevent execution.
    if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')):
        return "'" + text
    return text


@router.get('/calendar/export')
def export_calendar(f: CalendarFilters = Depends(filters),
    user=Depends(roles('ADM', 'ANL', 'FRM')), db=Depends(get_db)):
    today = date.today()
    query = calendar_query(user, f, today)
    rows = db.execute(query.order_by(FieldWork.planned_date, FieldWork.id).limit(EXPORT_LIMIT + 1)).all()
    if len(rows) > EXPORT_LIMIT:
        raise HTTPException(413, f'Export exceeds {EXPORT_LIMIT} rows; narrow the calendar filters')
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    columns = ['code', 'title', 'field_name', 'layer_name', 'season_year', 'crop', 'kind',
        'planned_date', 'completed_on', 'status', 'assignee_name', 'cost_kzt', 'quantity', 'unit', 'notes', 'is_overdue']
    writer.writerow(columns)
    for row in rows:
        item = calendar_item(row, user, today)
        writer.writerow([spreadsheet_cell(item[key]) for key in columns])
    payload = ('\ufeff' + buffer.getvalue()).encode('utf-8')
    return Response(payload, media_type='text/csv; charset=utf-8', headers={
        'Content-Disposition': f'attachment; filename="agro-calendar-{f.year}.csv"',
        'Cache-Control': 'no-store',
    })
