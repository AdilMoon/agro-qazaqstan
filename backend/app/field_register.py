"""Paged field register for the farm UI."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, and_, or_
from .db import get_db
from .auth import roles
from .models import Feature, Layer
from .agronomy_models import CropSeason
from .agronomy import season_json, field_access
from .services import layer_visibility
router=APIRouter(prefix='/api/agronomy',tags=['Agronomy'])

@router.get('/fields')
def fields(year:int=Query(...,ge=1950,le=2100),q:str=Query('',max_length=150),
    offset:int=Query(0,ge=0),limit:int=Query(24,ge=1,le=100),user=Depends(roles('ADM','ANL','FRM')),db=Depends(get_db)):
    query=select(Feature,Layer,CropSeason).join(Layer,Feature.layer_id==Layer.id).outerjoin(
        CropSeason,and_(CropSeason.feature_id==Feature.id,CropSeason.year==year)).where(
        Layer.workspace_id==user.workspace_id,layer_visibility(user),Feature.area_ha>0)
    if q: query=query.where(or_(Feature.properties['name'].as_string().ilike('%'+q+'%'),Layer.name.ilike('%'+q+'%')))
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    rows=db.execute(query.order_by(Layer.name,Feature.id).offset(offset).limit(limit))
    items=[]
    for feature,layer,season in rows:
        can_edit=user.role=='ADM' or (
            getattr(user,'workspace_role',None) in ('owner','manager','editor') and
            (layer.owner_id==user.id or user.workspace_role in ('owner','manager')))
        items.append(dict(id=feature.id,name=str(feature.properties.get('name') or layer.name),layer_id=layer.id,
            layer_name=layer.name,region=layer.region,area_ha=feature.area_ha,geometry=feature.geometry,
            demo=layer.demo,can_edit=can_edit,season=season_json(season) if season else None))
    return {'items':items,'total':total,'offset':offset,'limit':limit}


@router.get('/fields/{field_id}')
def field_detail(field_id: str, year: int = Query(..., ge=1950, le=2100),
    user=Depends(roles('ADM','ANL','FRM')), db=Depends(get_db)):
    feature, layer = field_access(db, field_id, user)
    season = db.scalar(select(CropSeason).where(CropSeason.feature_id == field_id, CropSeason.year == year))
    can_edit = user.role == 'ADM' or (
        getattr(user, 'workspace_role', None) in ('owner', 'manager', 'editor') and
        (layer.owner_id == user.id or user.workspace_role in ('owner', 'manager')))
    return dict(id=feature.id, name=str(feature.properties.get('name') or layer.name), layer_id=layer.id,
        layer_name=layer.name, region=layer.region, area_ha=feature.area_ha, geometry=feature.geometry,
        demo=layer.demo, can_edit=can_edit, season=season_json(season) if season else None)
