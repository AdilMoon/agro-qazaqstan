"""Workspace-scoped field register, SQL filters, totals and bounded CSV export."""
import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select, func, and_, or_

from .db import get_db
from .auth import roles
from .models import Feature, Layer
from .agronomy_models import CropSeason
from .agronomy_schemas import Crop
from .agronomy import season_json, field_access
from .calendar import spreadsheet_cell
from .services import layer_visibility

router = APIRouter(prefix='/api/agronomy', tags=['Agronomy'])
EXPORT_LIMIT = 5000
SeasonFilter = Literal['planned', 'active', 'harvested', 'closed', 'no_season']
Sort = Literal['name', 'area_desc', 'area_asc']


class RegisterFilters(BaseModel):
    year: int
    q: str = ''
    region: str = ''
    crop: Crop | None = None
    status: SeasonFilter | None = None
    sort: Sort = 'name'


def filters(
    year: int = Query(..., ge=1950, le=2100),
    q: str = Query('', max_length=150),
    region: str = Query('', max_length=100),
    crop: Crop | None = None,
    status: SeasonFilter | None = None,
    sort: Sort = 'name',
):
    return RegisterFilters(year=year, q=q.strip(), region=region, crop=crop, status=status, sort=sort)


def register_query(user, f):
    """Apply access and business filters before pagination, aggregation or export."""
    query = select(Feature, Layer, CropSeason).join(Layer, Feature.layer_id == Layer.id).outerjoin(
        CropSeason, and_(CropSeason.feature_id == Feature.id, CropSeason.year == f.year)).where(
        Layer.workspace_id == user.workspace_id, layer_visibility(user), Feature.area_ha > 0)
    if f.q:
        escaped = f.q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        pattern = '%' + escaped + '%'
        query = query.where(or_(
            Feature.properties['name'].as_string().ilike(pattern, escape='\\'),
            Layer.name.ilike(pattern, escape='\\')))
    if f.region:
        query = query.where(Layer.region == f.region)
    if f.crop:
        query = query.where(CropSeason.crop == f.crop)
    if f.status == 'no_season':
        query = query.where(CropSeason.id.is_(None))
    elif f.status:
        query = query.where(CropSeason.status == f.status)
    return query


def ordered(query, sort):
    name = func.lower(func.coalesce(func.nullif(Feature.properties['name'].as_string(), ''), Layer.name))
    keys = [name, Feature.id]
    if sort != 'name':
        keys.insert(0, Feature.area_ha.desc() if sort == 'area_desc' else Feature.area_ha.asc())
    return query.order_by(*keys)


def field_json(feature, layer, season, user):
    can_edit = user.role == 'ADM' or (
        getattr(user, 'workspace_role', None) in ('owner', 'manager', 'editor') and
        (layer.owner_id == user.id or user.workspace_role in ('owner', 'manager')))
    return dict(id=feature.id, name=str(feature.properties.get('name') or layer.name), layer_id=layer.id,
        layer_name=layer.name, region=layer.region, area_ha=feature.area_ha, geometry=feature.geometry,
        demo=layer.demo, can_edit=can_edit, season=season_json(season) if season else None)


@router.get('/fields')
def fields(f: RegisterFilters = Depends(filters), offset: int = Query(0, ge=0),
    limit: int = Query(24, ge=1, le=100), user=Depends(roles('ADM', 'ANL', 'FRM')), db=Depends(get_db)):
    query = register_query(user, f)
    base = query.with_only_columns(Feature.area_ha, CropSeason.status).subquery()
    total, area = db.execute(select(func.count(), func.coalesce(func.sum(base.c.area_ha), 0)).select_from(base)).one()
    counts = dict.fromkeys(('planned', 'active', 'harvested', 'closed', 'no_season'), 0)
    for status, count in db.execute(select(base.c.status, func.count()).group_by(base.c.status)):
        counts[status or 'no_season'] = count
    # Region options remain available when the current selection has no matches.
    regions_query = register_query(user, RegisterFilters(year=f.year)).with_only_columns(Layer.region)
    regions = list(db.scalars(regions_query.distinct().order_by(Layer.region)))
    rows = db.execute(ordered(query, f.sort).offset(offset).limit(limit))
    return dict(items=[field_json(*row, user) for row in rows], total=total, offset=offset, limit=limit,
        area_ha=round(float(area), 3), counts=counts, regions=regions)


@router.get('/fields/export')
def export_fields(f: RegisterFilters = Depends(filters),
    user=Depends(roles('ADM', 'ANL', 'FRM')), db=Depends(get_db)):
    # Project scalar columns only: geometry is unnecessary for a spreadsheet.
    query = register_query(user, f).with_only_columns(
        Feature.id, Feature.properties['name'].as_string(), Layer.name, Layer.region,
        Feature.area_ha, CropSeason.crop, CropSeason.status, CropSeason.area_ha, Layer.demo)
    rows = db.execute(ordered(query, f.sort).limit(EXPORT_LIMIT + 1)).all()
    if len(rows) > EXPORT_LIMIT:
        raise HTTPException(413, f'Export exceeds {EXPORT_LIMIT} rows; narrow the field filters')
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    writer.writerow(['field_id', 'field_name', 'layer_name', 'region', 'field_area_ha',
        'season_year', 'crop', 'season_status', 'season_area_ha', 'demo'])
    for fid, name, layer, region, area, crop, status, season_area, demo in rows:
        writer.writerow([spreadsheet_cell(value) for value in
            (fid, name or layer, layer, region, area, f.year, crop, status or 'no_season', season_area, demo)])
    return Response(('\ufeff' + buffer.getvalue()).encode('utf-8'), media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="agro-fields-{f.year}.csv"', 'Cache-Control': 'no-store'})


@router.get('/fields/{field_id}')
def field_detail(field_id: str, year: int = Query(..., ge=1950, le=2100),
    user=Depends(roles('ADM', 'ANL', 'FRM')), db=Depends(get_db)):
    feature, layer = field_access(db, field_id, user)
    season = db.scalar(select(CropSeason).where(CropSeason.feature_id == field_id, CropSeason.year == year))
    return field_json(feature, layer, season, user)
