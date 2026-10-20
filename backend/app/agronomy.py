"""Field seasons and work management. Business records never inherit PUB visibility."""
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, update, func
from .db import get_db, now
from .auth import roles
from .models import Feature, Layer, Membership, User
from .agronomy_models import CropSeason, FieldWork
from . import agronomy_schemas as schemas
from .services import get_layer, layer_visibility, code, dated, audit

router=APIRouter(prefix='/api',tags=['Agronomy'])
agro_user=roles('ADM','ANL','FRM')

def field_access(db,field_id,user,write=False):
    field=db.get(Feature,field_id)
    if not field: raise HTTPException(404,'Field not found')
    layer=get_layer(db,field.layer_id,user)
    if layer.workspace_id!=user.workspace_id: raise HTTPException(404,'Field not found in active workspace')
    if field.geometry.get('type') not in ('Polygon','MultiPolygon') or field.area_ha<=0:
        raise HTTPException(422,'Agronomic records require a polygon field with positive area')
    if write: get_layer(db,field.layer_id,user,True)
    return field,layer

def season_access(db,season_id,user,write=False):
    season=db.get(CropSeason,season_id)
    if not season: raise HTTPException(404,'Season not found')
    field,layer=field_access(db,season.feature_id,user,write)
    if write:
        # Serialize work edits and closing a season on SQLite and PostgreSQL.
        db.execute(update(CropSeason).where(CropSeason.id==season_id).values(revision=CropSeason.revision))
        db.refresh(season)
    return season,field,layer

def check_revision(row,expected):
    if row.revision!=expected: raise HTTPException(409,'Record changed; reload and retry with the current revision')

def editable(season):
    if season.status not in ('planned','active'): raise HTTPException(409,'Harvested and closed seasons are read-only')

def check_area(field,area):
    if area>Decimal(str(field.area_ha))+Decimal('.001'): raise HTTPException(422,'Season area exceeds field geometry area')

def log(db,user,action,row,**details):
    audit(db,user,action,row.code,workspace_id=user.workspace_id,**details)

def season_json(s):
    return dict(id=s.id,code=s.code,field_id=s.feature_id,year=s.year,crop=s.crop,variety=s.variety,
        area_ha=str(s.area_ha),sowing_date=s.sowing_date,harvest_date=s.harvest_date,
        harvest_t=str(s.harvest_t) if s.harvest_t is not None else None,
        yield_t_ha=round(float(s.harvest_t/s.area_ha),3) if s.harvest_t is not None else None,
        status=s.status,notes=s.notes,revision=s.revision,created_by=s.created_by,created_at=s.created_at,updated_at=s.updated_at)

def work_json(w):
    return dict(id=w.id,code=w.code,season_id=w.season_id,kind=w.kind,title=w.title,
        planned_date=w.planned_date,completed_on=w.completed_on,assignee_id=w.assignee_id,status=w.status,
        cost_kzt=str(w.cost_kzt),quantity=str(w.quantity) if w.quantity is not None else None,
        unit=w.unit,notes=w.notes,revision=w.revision,created_by=w.created_by,created_at=w.created_at,updated_at=w.updated_at)

def season_query(user):
    return select(CropSeason).join(Feature).join(Layer).where(Layer.workspace_id==user.workspace_id,layer_visibility(user))

def work_query(user):
    return select(FieldWork).join(CropSeason).join(Feature).join(Layer).where(Layer.workspace_id==user.workspace_id,layer_visibility(user))

@router.get('/agronomy/catalog')
def catalog(user=Depends(agro_user)):
    from typing import get_args
    return {'crops':list(get_args(schemas.Crop)),'work_kinds':list(get_args(schemas.WorkKind)),
        'quantity_units':['kg','t','l','m3','ha','hours'],'currency':'KZT'}

@router.post('/fields/{field_id}/seasons',status_code=201,response_model=schemas.SeasonRead)
def create_season(field_id:str,body:schemas.SeasonInput,user=Depends(agro_user),db=Depends(get_db)):
    field,layer=field_access(db,field_id,user,True)
    check_area(field,body.area_ha)
    if db.scalar(select(CropSeason.id).where(CropSeason.feature_id==field_id,CropSeason.year==body.year)):
        raise HTTPException(409,'A season already exists for this field and year')
    season=CropSeason(code=code(db,dated('SEA')),feature_id=field_id,created_by=user.id,**body.model_dump())
    db.add(season);db.flush();log(db,user,'season.created',season,field_id=field_id)
    db.commit();return season_json(season)

@router.get('/fields/{field_id}/seasons',response_model=schemas.SeasonPage)
def field_history(field_id:str,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=150),user=Depends(agro_user),db=Depends(get_db)):
    field_access(db,field_id,user)
    query=select(CropSeason).where(CropSeason.feature_id==field_id)
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    rows=db.scalars(query.order_by(CropSeason.year.desc()).offset(offset).limit(limit)).all()
    # Compare only consecutive years; a gap does not imply continuous monoculture.
    prior={s.year:s.crop for s in db.scalars(query)}
    return {'items':[{**season_json(s),'same_crop_as_previous_year':prior.get(s.year-1)==s.crop} for s in rows],
        'total':total,'offset':offset,'limit':limit}

@router.get('/seasons/{season_id}',response_model=schemas.SeasonRead)
def get_season(season_id:str,user=Depends(agro_user),db=Depends(get_db)):
    season,_,_=season_access(db,season_id,user)
    return season_json(season)

@router.patch('/seasons/{season_id}',response_model=schemas.SeasonRead)
def change_season(season_id:str,body:schemas.SeasonUpdate,user=Depends(agro_user),db=Depends(get_db)):
    season,field,_=season_access(db,season_id,user,True)
    editable(season);check_revision(season,body.expected_revision);check_area(field,body.area_ha)
    if body.year!=season.year: raise HTTPException(422,'Season year is immutable')
    changes=body.model_dump(exclude={'expected_revision'})
    changed_fields=[key for key,value in changes.items() if getattr(season,key)!=value]
    for key,value in changes.items(): setattr(season,key,value)
    season.revision+=1;season.updated_at=now()
    log(db,user,'season.updated',season,changed_fields=changed_fields);db.commit();return season_json(season)

@router.post('/seasons/{season_id}/status',response_model=schemas.SeasonRead)
def season_status(season_id:str,body:schemas.SeasonStatus,user=Depends(agro_user),db=Depends(get_db)):
    season,_,_=season_access(db,season_id,user,True)
    check_revision(season,body.expected_revision)
    allowed={'planned':{'active'},'active':{'harvested'},'harvested':{'closed'},'closed':set()}
    if season.crop in ('fallow','pasture'): allowed['active'].add('closed')
    if body.status not in allowed[season.status]: raise HTTPException(409,'Invalid season status transition')
    if body.status=='harvested' and (season.harvest_date is None or season.harvest_t is None):
        raise HTTPException(422,'Harvest date and harvest quantity are required')
    if body.status=='harvested' and season.harvest_date>date.today(): raise HTTPException(422,'Actual harvest date cannot be in the future')
    if body.status in ('harvested','closed'):
        if db.scalar(select(FieldWork.id).where(FieldWork.season_id==season.id,FieldWork.status.in_(['planned','in_progress'])).limit(1)):
            raise HTTPException(409,'Complete or cancel outstanding work first')
    previous=season.status;season.status=body.status;season.revision+=1;season.updated_at=now()
    log(db,user,'season.status_changed',season,previous=previous,status=body.status)
    db.commit();return season_json(season)

def validate_work(db,body,season,workspace_id):
    if not season.year-1<=body.planned_date.year<=season.year+1: raise HTTPException(422,'Work date is outside the season window')
    if body.assignee_id:
        person=db.get(User,body.assignee_id)
        membership=db.get(Membership,(workspace_id,body.assignee_id))
        if not person or not person.active or not person.verified or person.role=='GST' or not membership:
            raise HTTPException(422,'Assignee must be an active verified member of this workspace')

@router.post('/seasons/{season_id}/work',status_code=201,response_model=schemas.WorkRead)
def create_work(season_id:str,body:schemas.WorkInput,user=Depends(agro_user),db=Depends(get_db)):
    season,_,_=season_access(db,season_id,user,True);editable(season)
    validate_work(db,body,season,user.workspace_id)
    work=FieldWork(code=code(db,dated('WRK')),season_id=season.id,created_by=user.id,**body.model_dump())
    db.add(work);db.flush();log(db,user,'work.created',work,season_id=season.id)
    db.commit();return work_json(work)

@router.get('/field-work',response_model=schemas.WorkPage)
def list_work(date_from:date|None=None,date_to:date|None=None,status:str|None=Query(None,pattern='^(planned|in_progress|completed|cancelled)$'),
    season_id:str|None=None,assignee_id:str|None=None,offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=200),
    user=Depends(agro_user),db=Depends(get_db)):
    if date_from and date_to and date_from>date_to: raise HTTPException(422,'date_from must not exceed date_to')
    query=work_query(user)
    if date_from: query=query.where(FieldWork.planned_date>=date_from)
    if date_to: query=query.where(FieldWork.planned_date<=date_to)
    if status: query=query.where(FieldWork.status==status)
    if season_id: query=query.where(FieldWork.season_id==season_id)
    if assignee_id: query=query.where(FieldWork.assignee_id==assignee_id)
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    rows=db.scalars(query.order_by(FieldWork.planned_date,FieldWork.id).offset(offset).limit(limit))
    return {'items':[work_json(w) for w in rows],'total':total,'offset':offset,'limit':limit}

def work_access(db,work_id,user,write=False):
    work=db.get(FieldWork,work_id)
    if not work: raise HTTPException(404,'Work not found')
    season,_,_=season_access(db,work.season_id,user,write)
    if write: db.refresh(work)
    return work,season

@router.get('/field-work/{work_id}',response_model=schemas.WorkRead)
def get_work(work_id:str,user=Depends(agro_user),db=Depends(get_db)):
    work,_=work_access(db,work_id,user)
    return work_json(work)

@router.patch('/field-work/{work_id}',response_model=schemas.WorkRead)
def change_work(work_id:str,body:schemas.WorkUpdate,user=Depends(agro_user),db=Depends(get_db)):
    work,season=work_access(db,work_id,user,True);editable(season);check_revision(work,body.expected_revision)
    if work.status not in ('planned','in_progress'): raise HTTPException(409,'Finished work is read-only')
    validate_work(db,body,season,user.workspace_id)
    changes=body.model_dump(exclude={'expected_revision'})
    changed_fields=[key for key,value in changes.items() if getattr(work,key)!=value]
    for key,value in changes.items(): setattr(work,key,value)
    work.revision+=1;work.updated_at=now();log(db,user,'work.updated',work,changed_fields=changed_fields)
    db.commit();return work_json(work)

@router.post('/field-work/{work_id}/status',response_model=schemas.WorkRead)
def work_status(work_id:str,body:schemas.WorkStatus,user=Depends(agro_user),db=Depends(get_db)):
    work,season=work_access(db,work_id,user,True);editable(season);check_revision(work,body.expected_revision)
    allowed={'planned':{'in_progress','cancelled'},'in_progress':{'completed','cancelled'},'completed':set(),'cancelled':set()}
    if body.status not in allowed[work.status]: raise HTTPException(409,'Invalid work status transition')
    if body.completed_on and not season.year-1<=body.completed_on.year<=season.year+1:
        raise HTTPException(422,'Completion date is outside the season window')
    previous=work.status;work.status=body.status;work.completed_on=body.completed_on
    work.revision+=1;work.updated_at=now();log(db,user,'work.status_changed',work,previous=previous,status=body.status)
    db.commit();return work_json(work)

@router.get('/agronomy/summary')
def summary(year:int=Query(...,ge=1950,le=2100),user=Depends(agro_user),db=Depends(get_db)):
    seasons=season_query(user).where(CropSeason.year==year).subquery()
    crops=db.execute(select(seasons.c.crop,func.count(),func.sum(seasons.c.area_ha)).group_by(seasons.c.crop)).all()
    harvested=db.execute(select(func.coalesce(func.sum(seasons.c.harvest_t),0),func.coalesce(func.sum(seasons.c.area_ha),0)).where(
        seasons.c.status.in_(['harvested','closed']),seasons.c.harvest_t.is_not(None))).one()
    costs=dict(db.execute(select(FieldWork.status,func.sum(FieldWork.cost_kzt)).where(
        FieldWork.season_id.in_(select(seasons.c.id))).group_by(FieldWork.status)).all())
    completed=costs.get('completed',Decimal(0))
    return {'year':year,'workspace_id':user.workspace_id,'seasons':sum(r[1] for r in crops),
        'crops':[{'crop':c,'fields':n,'registered_area_ha':str(a)} for c,n,a in crops],
        'harvest_t':str(harvested[0]),'harvested_area_ha':str(harvested[1]),
        'weighted_yield_t_ha':round(float(harvested[0]/harvested[1]),3) if harvested[1] else None,
        'completed_work_cost_kzt':str(completed),
        'pending_work_cost_kzt':str(costs.get('planned',Decimal(0))+costs.get('in_progress',Decimal(0))),
        'cost_note':'Recorded work amounts, not accounting profit. Completed costs may include unharvested fields.'}

@router.post('/fields/{field_id}/monitoring',status_code=202)
def monitor_field(field_id:str,body:schemas.FieldAnalysis,request:Request,user=Depends(roles('ADM','ANL')),db=Depends(get_db)):
    from .main import analyze
    from .schemas import Analyze
    field,field_layer=field_access(db,field_id,user,True)
    source=get_layer(db,body.layer_id,user)
    rank={'PUB':0,'INT':1,'RES':2,'CONF':3}
    if source.workspace_id!=user.workspace_id or source.access=='PUB' or rank[source.access]<rank[field_layer.access]:
        raise HTTPException(422,'Use a private raster in the same workspace with confidentiality at least as high as the field')
    return analyze(Analyze(**body.model_dump(),aoi=field.geometry),request,user,db)
