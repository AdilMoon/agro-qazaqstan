"""Personal report archive. Source access is rechecked in the active workspace."""
from datetime import date, datetime, time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .auth import current_user
from .db import get_db
from .models import Layer, Report
from .services import visible_layers

router = APIRouter(prefix='/api/report-center', tags=['Reports'])


def report_access(db, report_id, user):
    report = db.get(Report, report_id)
    if not report or (report.owner_id != user.id and user.role != 'ADM'):
        raise HTTPException(404, 'Report not found')
    return report


def source_ids(report):
    return list(dict.fromkeys((report.parameters or {}).get('layer_ids', [])))


def file_size(report):
    try:
        path = Path(report.path)
        return path.stat().st_size if path.is_file() else None
    except OSError:
        return None


def serialize_reports(db, user, reports, detail=False):
    ids = {lid for report in reports for lid in source_ids(report)}
    layers = {layer.id: layer for layer in db.scalars(visible_layers(user).where(Layer.id.in_(ids)))} if ids else {}
    result = []
    for report in reports:
        required = source_ids(report)
        restricted = sum(lid not in layers for lid in required)
        size = file_size(report) if not restricted else None
        status = 'restricted' if restricted else 'missing' if size is None else 'ready'
        item = dict(id=report.id, code=report.code, title=report.title, format=report.format,
                    created_at=report.created_at.isoformat(), layer_count=len(required),
                    status=status, size_bytes=size)
        if detail:
            # Never return names, IDs or metadata of sources that are no longer visible.
            item['restricted_sources'] = restricted
            item['sources'] = [dict(id=layers[lid].id, code=layers[lid].code, name=layers[lid].name,
                                    kind=layers[lid].kind, region=layers[lid].region, demo=layers[lid].demo)
                               for lid in required if lid in layers]
        result.append(item)
    return result


def archive_query(user, q='', format=None, date_from=None, date_to=None):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, 'Start date must not be after end date')
    statement = select(Report).where(Report.owner_id == user.id)
    if q.strip():
        escaped = q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        statement = statement.where(or_(Report.title.ilike(f'%{escaped}%', escape='\\'),
                                       Report.code.ilike(f'%{escaped}%', escape='\\')))
    if format:
        statement = statement.where(Report.format == format)
    if date_from:
        statement = statement.where(Report.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        statement = statement.where(Report.created_at <= datetime.combine(date_to, time.max))
    return statement


@router.get('')
def archive(q: str = Query('', max_length=150), format: Literal['pdf', 'xlsx'] | None = None,
            date_from: date | None = None, date_to: date | None = None,
            sort: Literal['newest', 'oldest'] = 'newest',
            offset: int = Query(0, ge=0), limit: int = Query(12, ge=1, le=50),
            user=Depends(current_user), db: Session = Depends(get_db)):
    statement = archive_query(user, q, format, date_from, date_to)
    subset = statement.subquery()
    counts = dict(db.execute(select(subset.c.format, func.count()).group_by(subset.c.format)).all())
    total = sum(counts.values())
    ordering = (Report.created_at.desc(), Report.id.desc()) if sort == 'newest' else (Report.created_at, Report.id)
    reports = list(db.scalars(statement.order_by(*ordering).offset(offset).limit(limit)))
    return dict(items=serialize_reports(db, user, reports), total=total, counts=counts, offset=offset, limit=limit)


@router.get('/{report_id}')
def detail(report_id: str, user=Depends(current_user), db: Session = Depends(get_db)):
    report = report_access(db, report_id, user)
    return serialize_reports(db, user, [report], detail=True)[0]
