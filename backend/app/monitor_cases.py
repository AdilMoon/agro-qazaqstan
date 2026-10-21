"""Workspace-scoped triage, revision checks and linked field inspections."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func, update, case, or_
from shapely.geometry import shape, box

from .db import get_db, now
from .auth import roles
from .models import Anomaly, AnalysisResult, Layer, User, Membership, RasterDataset, Feature
from .monitor_models import MonitorCase, MonitorEvent
from .agronomy_models import CropSeason, FieldWork
from .agronomy import season_access, editable, validate_work, work_query, log
from .agronomy_schemas import WorkInput
from .services import layer_visibility, get_layer, allowed_levels, audit, code, dated
from .tenancy import require_editor

router = APIRouter(prefix='/api/monitoring', tags=['Monitoring workflow'])
monitor_user = roles('ADM', 'ANL', 'FRM')
State = Literal['new', 'in_progress', 'resolved', 'dismissed']
state_expr = func.coalesce(MonitorCase.status, 'new')


class Change(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    expected_revision: int = Field(ge=0)
    status: State
    assignee_id: str | None = Field(default=None, min_length=1, max_length=36)
    due_date: date | None = None
    comment: str = Field(min_length=3, max_length=2000)


class Inspection(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    expected_revision: int = Field(ge=0)
    season_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=2, max_length=150)
    planned_date: date
    comment: str = Field(min_length=3, max_length=2000)


def issues_query(user):
    return (select(Anomaly, AnalysisResult, Layer, MonitorCase)
            .join(AnalysisResult, Anomaly.analysis_id == AnalysisResult.id)
            .join(Layer, AnalysisResult.layer_id == Layer.id)
            .outerjoin(MonitorCase, MonitorCase.anomaly_id == Anomaly.id)
            .where(Layer.workspace_id == user.workspace_id, layer_visibility(user)))


def load_issue(db, issue_id, user, write=False):
    row = db.execute(issues_query(user).where(Anomaly.id == issue_id).execution_options(populate_existing=True)).first()
    if not row:
        raise HTTPException(404, 'Signal not found in active workspace')
    if write:
        require_editor(user)
        get_layer(db, row[2].id, user, True)
        # Lock the always-present source row, including before a case is first created.
        db.execute(update(Anomaly).where(Anomaly.id == issue_id).values(acknowledged=Anomaly.acknowledged))
        row = db.execute(issues_query(user).where(Anomaly.id == issue_id).execution_options(populate_existing=True)).one()
    return row


def mutable_case(db, row, expected_revision):
    current = row[3]
    if (current.revision if current else 0) != expected_revision:
        raise HTTPException(409, 'Signal changed; reload before saving')
    if current is None:
        current = MonitorCase(anomaly_id=row[0].id, status='new', revision=0)
        db.add(current)
    return current


def can_edit(layer, user):
    return user.role == 'ADM' or (user.workspace_role in ('owner', 'manager', 'editor') and
                                (layer.owner_id == user.id or user.workspace_role in ('owner', 'manager')))


def eligible_assignees(db, user, layer):
    rows = db.execute(select(User).join(Membership).where(Membership.workspace_id == user.workspace_id,
        Membership.role.in_(['owner', 'manager', 'editor']), User.active.is_(True),
        User.verified.is_(True), User.role != 'GST').order_by(User.name, User.id))
    return [dict(id=p.id, name=p.name) for p in rows.scalars() if layer.access in allowed_levels(p)]


def check_assignee(db, user, layer, assignee_id):
    if assignee_id and not any(p['id'] == assignee_id for p in eligible_assignees(db, user, layer)):
        raise HTTPException(422, 'Assignee must be an active editor with access to the source')


def item_json(row, user):
    signal, job, layer, workflow = row
    status = workflow.status if workflow else 'new'
    due = workflow.due_date if workflow else None
    return dict(id=signal.id, code=signal.code, message=signal.message, severity=signal.severity,
        status=status, revision=workflow.revision if workflow else 0,
        assignee_id=workflow.assignee_id if workflow else None, due_date=due,
        overdue=bool(due and due < now().date() and status in ('new', 'in_progress')),
        has_inspection=bool(workflow and workflow.work_id), layer_id=layer.id, layer_name=layer.name,
        analysis_id=job.id, index=job.index_name, created_at=signal.created_at,
        acquired_at=job.statistics.get('acquired_at') or layer.metadata_json.get('acquired_at'),
        mean=job.statistics.get('mean'), low_percent=job.statistics.get('low_percent'),
        low_threshold=job.parameters.get('low_threshold'), delta=job.statistics.get('delta'),
        demo=bool(layer.demo or job.statistics.get('demo')), can_edit=can_edit(layer, user))


@router.get('/issues')
def issues(status: Literal['open', 'all', 'new', 'in_progress', 'resolved', 'dismissed'] = 'open',
           severity: Literal['low', 'medium', 'high'] | None = None, mine: bool = False,
           overdue: bool = False, q: str = Query('', max_length=150),
           offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
           user=Depends(monitor_user), db=Depends(get_db)):
    statement = issues_query(user)
    if status == 'open': statement = statement.where(state_expr.in_(['new', 'in_progress']))
    elif status != 'all': statement = statement.where(state_expr == status)
    if severity: statement = statement.where(Anomaly.severity == severity)
    if mine: statement = statement.where(MonitorCase.assignee_id == user.id)
    if overdue: statement = statement.where(MonitorCase.due_date < now().date(), state_expr.in_(['new', 'in_progress']))
    if q.strip():
        term = '%' + q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        statement = statement.where(or_(Anomaly.code.ilike(term, escape='\\'), Layer.name.ilike(term, escape='\\')))
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    priority = case((Anomaly.severity == 'high', 0), (Anomaly.severity == 'medium', 1), else_=2)
    rows = db.execute(statement.order_by(priority, Anomaly.created_at.desc(), Anomaly.id).offset(offset).limit(limit))
    return dict(items=[item_json(row, user) for row in rows], total=total, offset=offset, limit=limit)


@router.get('/summary')
def summary(user=Depends(monitor_user), db=Depends(get_db)):
    base = issues_query(user)
    def count(statement): return db.scalar(select(func.count()).select_from(statement.subquery()))
    opened = base.where(state_expr.in_(['new', 'in_progress']))
    latest = db.scalar(select(func.max(RasterDataset.acquired_at)).join(Layer).where(
        Layer.workspace_id == user.workspace_id, layer_visibility(user)))
    return dict(open=count(opened), high=count(opened.where(Anomaly.severity == 'high')),
        mine=count(opened.where(MonitorCase.assignee_id == user.id)),
        overdue=count(opened.where(MonitorCase.due_date < now().date())),
        overdue_work=count(work_query(user).where(FieldWork.status.in_(['planned', 'in_progress']), FieldWork.planned_date < now().date())),
        failed_jobs=count(select(AnalysisResult).join(Layer).where(Layer.workspace_id == user.workspace_id,
            layer_visibility(user), AnalysisResult.status == 'failed')),
        latest_acquired_at=latest, as_of=now(), date_basis='UTC')


def issue_detail(db, row, user):
    result = item_json(row, user)
    result['assignees'] = eligible_assignees(db, user, row[2])
    events = db.execute(select(MonitorEvent, User.name).join(User, MonitorEvent.actor_id == User.id)
        .where(MonitorEvent.anomaly_id == row[0].id).order_by(MonitorEvent.created_at.desc(), MonitorEvent.id.desc()).limit(100))
    result['events'] = [dict(id=e.id, actor=name, action=e.action, comment=e.comment,
        details=e.details, created_at=e.created_at) for e, name in events]
    result['work'] = None
    if row[3] and row[3].work_id:
        work = db.scalar(work_query(user).where(FieldWork.id == row[3].work_id))
        if work: result['work'] = dict(id=work.id, code=work.code, title=work.title, status=work.status, planned_date=work.planned_date)
        # The linked field can have stricter ACL than the raster.
    return result


@router.get('/issues/{issue_id}')
def detail(issue_id: str, user=Depends(monitor_user), db=Depends(get_db)):
    return issue_detail(db, load_issue(db, issue_id, user), user)


def record_event(db, row, workflow, user, action, comment, details):
    workflow.revision += 1
    workflow.updated_at = now()
    db.flush()
    db.add(MonitorEvent(anomaly_id=row[0].id, actor_id=user.id, action=action, comment=comment, details=details))
    audit(db, user, 'monitor.'+action, row[0].code, workspace_id=user.workspace_id, **details)
    db.flush()


def apply_change(db, issue_id, body, user):
    row = load_issue(db, issue_id, user, True)
    workflow = mutable_case(db, row, body.expected_revision)
    check_assignee(db, user, row[2], body.assignee_id)
    if body.status in ('resolved', 'dismissed') and workflow.work_id:
        work = db.get(FieldWork, workflow.work_id)
        if work and work.status in ('planned', 'in_progress'):
            raise HTTPException(409, 'Complete or cancel the linked inspection before closing the signal')
    before = dict(status=workflow.status, assignee_id=workflow.assignee_id,
                  due_date=str(workflow.due_date) if workflow.due_date else None)
    workflow.status, workflow.assignee_id, workflow.due_date = body.status, body.assignee_id, body.due_date
    record_event(db, row, workflow, user, 'updated', body.comment,
        dict(before=before, status=body.status, assignee_id=body.assignee_id,
             due_date=body.due_date.isoformat() if body.due_date else None))
    return workflow


@router.patch('/issues/{issue_id}')
def change(issue_id: str, body: Change, user=Depends(monitor_user), db=Depends(get_db)):
    apply_change(db, issue_id, body, user); db.commit()
    return detail(issue_id, user, db)


def footprint(db, row):
    if row[1].parameters.get('aoi'): return shape(row[1].parameters['aoi'])
    raster = db.scalar(select(RasterDataset).where(RasterDataset.layer_id == row[2].id))
    if not raster: raise HTTPException(409, 'Source extent unavailable')
    return box(*raster.bounds)


@router.get('/issues/{issue_id}/seasons')
def seasons(issue_id: str, year: int = Query(..., ge=1950, le=2100),
            user=Depends(monitor_user), db=Depends(get_db)):
    row = load_issue(db, issue_id, user)
    extent = footprint(db, row)
    statement = select(CropSeason, Feature, Layer).select_from(CropSeason).join(Feature, CropSeason.feature_id == Feature.id).join(Layer, Feature.layer_id == Layer.id).where(
        Layer.workspace_id == user.workspace_id, layer_visibility(user), CropSeason.year == year,
        CropSeason.status.in_(['planned', 'active'])).order_by(CropSeason.code)
    rows = db.execute(statement.limit(501)).all()
    if len(rows) > 500: raise HTTPException(422, 'Too many seasons for inspection selection')
    return [dict(id=s.id, name=f.properties.get('name', l.name), code=s.code, year=s.year)
            for s, f, l in rows if can_edit(l, user) and extent.intersection(shape(f.geometry)).area > 0]


def apply_inspection(db, issue_id, body, user):
    row = load_issue(db, issue_id, user, True)
    workflow = mutable_case(db, row, body.expected_revision)
    if workflow.work_id or workflow.status not in ('new', 'in_progress'):
        raise HTTPException(409, 'Signal already has an inspection or is closed')
    season, field, layer = season_access(db, body.season_id, user, True)
    editable(season)
    if footprint(db, row).intersection(shape(field.geometry)).area <= 0:
        raise HTTPException(422, 'Selected field does not overlap the source extent')
    check_assignee(db, user, row[2], workflow.assignee_id)
    check_assignee(db, user, layer, workflow.assignee_id)
    payload = WorkInput(kind='scouting', title=body.title, planned_date=body.planned_date,
        assignee_id=workflow.assignee_id, notes=body.comment)
    validate_work(db, payload, season, user.workspace_id)
    work = FieldWork(code=code(db, dated('WRK')), season_id=season.id, created_by=user.id, **payload.model_dump())
    db.add(work); db.flush()
    workflow.work_id, workflow.status = work.id, 'in_progress'
    log(db, user, 'work.created', work, season_id=season.id)
    record_event(db, row, workflow, user, 'inspection_created', body.comment, dict(status='in_progress'))
    return work


@router.post('/issues/{issue_id}/inspection', status_code=201)
def inspection(issue_id: str, body: Inspection, user=Depends(monitor_user), db=Depends(get_db)):
    apply_inspection(db, issue_id, body, user); db.commit()
    return detail(issue_id, user, db)
