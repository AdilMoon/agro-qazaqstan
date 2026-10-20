from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import date
from decimal import Decimal
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app import main
from app.db import SessionLocal
from app.models import User, AnalysisResult
from app.agronomy_models import CropSeason, FieldWork
from app.jobs import run_analysis
from test_api import create, raster_bytes

def field(client,polygon,access='INT'):
    layer=create(client,polygon,access)
    fid=client.get('/api/layers/'+layer['id']+'/features').json()['features'][0]['id']
    return layer,fid

def season(client,fid,**overrides):
    body={'year':2025,'crop':'wheat','area_ha':'50.000',**overrides}
    result=client.post(f'/api/fields/{fid}/seasons',json=body)
    assert result.status_code==201,result.text
    return result.json()

def work(client,sid,**overrides):
    result=client.post(f'/api/seasons/{sid}/work',json={'kind':'sowing','title':'Spring sowing','planned_date':'2025-05-01','cost_kzt':'25000.50',**overrides})
    assert result.status_code==201,result.text
    return result.json()

def transition(client,resource,row,status,**extra):
    result=client.post(f'/api/{resource}/{row["id"]}/status',json={'status':status,'expected_revision':row['revision'],**extra})
    assert result.status_code==200,result.text
    return result.json()

def test_season_work_harvest_summary_and_preserved_history(client,login,polygon):
    user=login('FRM'); layer,fid=field(client,polygon)
    s=season(client,fid,sowing_date='2025-05-01',harvest_date='2025-09-01',harvest_t='125')
    assert s['yield_t_ha']==2.5
    s=transition(client,'seasons',s,'active')
    w=work(client,s['id'],assignee_id=user['id'],quantity='100',unit='kg')
    assert client.post(f'/api/seasons/{s["id"]}/status',json={'status':'harvested','expected_revision':s['revision']}).status_code==409
    w=transition(client,'field-work',w,'in_progress')
    w=transition(client,'field-work',w,'completed',completed_on='2025-05-02')
    s=transition(client,'seasons',s,'harvested');s=transition(client,'seasons',s,'closed')
    total=client.get('/api/agronomy/summary?year=2025').json()
    assert total['seasons']==1 and Decimal(total['harvest_t'])==125
    assert total['weighted_yield_t_ha']==2.5
    assert Decimal(total['completed_work_cost_kzt'])==Decimal('25000.50')
    assert Decimal(total['pending_work_cost_kzt'])==0
    assert client.post(f'/api/seasons/{s["id"]}/work',json={'kind':'scouting','title':'Late work','planned_date':'2025-09-05'}).status_code==409
    assert client.delete('/api/layers/'+layer['id']).status_code==409
    assert client.get(f'/api/fields/{fid}/seasons').json()['items'][0]['status']=='closed'

def test_public_geometry_does_not_publish_business_records(client,login,polygon):
    login('ANL'); layer,fid=field(client,polygon,'PUB');s=season(client,fid);w=work(client,s['id'])
    login('FRM')
    assert client.get('/api/layers/'+layer['id']).status_code==200
    for path in (f'/api/fields/{fid}/seasons',f'/api/seasons/{s["id"]}',f'/api/field-work/{w["id"]}',f'/api/fields/{fid}/timeline'):
        assert client.get(path).status_code==404,path
    assert client.get('/api/field-work').json()['total']==0
    assert client.get('/api/agronomy/summary?year=2025').json()['seasons']==0

def test_revisions_duplicates_geometry_and_dates(client,login,polygon):
    login();_,fid=field(client,polygon);s=season(client,fid)
    assert client.post(f'/api/fields/{fid}/seasons',json={'year':2025,'crop':'barley','area_ha':50}).status_code==409
    assert client.post(f'/api/fields/{fid}/seasons',json={'year':2026,'crop':'barley','area_ha':999999}).status_code==422
    body={'year':2025,'crop':'barley','area_ha':50,'expected_revision':1}
    assert client.patch('/api/seasons/'+s['id'],json=body).json()['revision']==2
    assert client.patch('/api/seasons/'+s['id'],json=body).status_code==409
    assert client.patch('/api/seasons/'+s['id'],json={**body,'expected_revision':2,'year':2026}).status_code==422
    assert client.post('/api/seasons/'+s['id']+'/status',json={'status':'closed','expected_revision':2}).status_code==409
    points={'type':'Feature','geometry':{'type':'Point','coordinates':[69,51]},'properties':{}}
    _,point=field(client,points)
    assert client.post(f'/api/fields/{point}/seasons',json={'year':2025,'crop':'wheat','area_ha':1}).status_code==422

@pytest.mark.parametrize('invalid',[
    {'year':1900},{'crop':'invented'},{'area_ha':'NaN'},
    {'sowing_date':'2025-09-01','harvest_date':'2025-05-01'},
    {'harvest_t':10},{'sowing_date':'2020-05-01'},{'unexpected':'ignored?'},
])
def test_season_input_validation(client,login,polygon,invalid):
    login();_,fid=field(client,polygon)
    assert client.post(f'/api/fields/{fid}/seasons',json={'year':2025,'crop':'wheat','area_ha':50,**invalid}).status_code==422

def test_work_revision_calendar_cancellation_and_assignee(client,login,polygon):
    login();_,fid=field(client,polygon);s=season(client,fid)
    body={'kind':'sowing','title':'Plan sowing','planned_date':'2025-05-01'}
    url='/api/seasons/'+s['id']+'/work'
    for wrong in ({'assignee_id':'missing'},{'quantity':10},{'cost_kzt':-1},{'planned_date':'2020-01-01'}):
        assert client.post(url,json={**body,**wrong}).status_code==422
    w=work(client,s['id'])
    assert client.patch('/api/field-work/'+w['id'],json={**body,'expected_revision':1,'cost_kzt':'123.45'}).json()['revision']==2
    assert client.patch('/api/field-work/'+w['id'],json={**body,'expected_revision':1}).status_code==409
    w=client.get('/api/field-work/'+w['id']).json()
    assert client.post('/api/field-work/'+w['id']+'/status',json={'status':'completed','expected_revision':2,'completed_on':'2025-05-02'}).status_code==409
    result=client.get('/api/field-work?date_from=2025-05-01&date_to=2025-05-01&status=planned&limit=1').json()
    assert result['total']==1
    assert client.get('/api/field-work?date_from=2025-05-02&date_to=2025-05-01').status_code==422
    w=transition(client,'field-work',w,'cancelled')
    assert client.patch('/api/field-work/'+w['id'],json={**body,'expected_revision':w['revision']}).status_code==409
    assert Decimal(client.get('/api/agronomy/summary?year=2025').json()['pending_work_cost_kzt'])==0

def test_viewer_can_read_but_cannot_change_business_records(client,login,polygon):
    login();wid=client.post('/api/workspaces',json={'name':'Farm team'}).json()['id']
    client.post(f'/api/workspaces/{wid}/members',json={'email':'frm@example.com','role':'viewer'})
    client.headers['X-Workspace-ID']=wid;_,fid=field(client,polygon);s=season(client,fid)
    client.headers.pop('X-Workspace-ID');login('FRM');client.headers['X-Workspace-ID']=wid
    assert client.get('/api/seasons/'+s['id']).status_code==200
    assert client.post('/api/seasons/'+s['id']+'/work',json={'kind':'scouting','title':'Inspect','planned_date':'2025-06-01'}).status_code==403
    assert client.post('/api/fields/'+fid+'/seasons',json={'year':2026,'crop':'wheat','area_ha':50}).status_code==403

def test_rotation_and_fallow_season(client,login,polygon):
    login();_,fid=field(client,polygon)
    season(client,fid,year=2023);season(client,fid,year=2024)
    current=season(client,fid,year=2025,crop='fallow')
    rows=client.get('/api/fields/'+fid+'/seasons?limit=2').json()
    assert rows['total']==3
    assert rows['items'][0]['same_crop_as_previous_year'] is False
    assert rows['items'][1]['same_crop_as_previous_year'] is True
    current=transition(client,'seasons',current,'active')
    assert transition(client,'seasons',current,'closed')['status']=='closed'

def test_field_monitoring_timeline_and_comparison(client,login,monkeypatch):
    login();monkeypatch.setattr(main,'dispatch',lambda _:None)
    polygon={'type':'Feature','geometry':{'type':'Polygon','coordinates':[[[69,51],[69.5,51],[69.5,52],[69,52],[69,51]]]},'properties':{}}
    _,fid=field(client,polygon)
    jobs=[]
    for day in ('2025-06-01','2025-07-01'):
        r=client.post('/api/layers/upload',files={'file':('r.tif',raster_bytes(),'image/tiff')},data={'name':'Satellite','acquired_at':day,'access':'INT'})
        lid=r.json()['id']
        response=client.post(f'/api/fields/{fid}/monitoring',json={'layer_id':lid},headers={'Idempotency-Key':'field-'+day})
        assert response.status_code==202,response.text
        jid=response.json()['id'];run_analysis(jid);jobs.append(jid)
    timeline=client.get(f'/api/fields/{fid}/timeline').json()
    assert timeline['total']==2 and timeline['items'][0]['valid_pixels']==127
    assert client.get(f'/api/fields/{fid}/timeline?date_from=2025-07-01').json()['total']==1
    compared=client.get('/api/analysis-comparisons',params={'first_id':jobs[0],'second_id':jobs[1]})
    assert compared.status_code==200,compared.text
    assert compared.json()['mean_delta']==0 and compared.json()['days_between']==30
    assert client.get('/api/analysis-comparisons',params={'first_id':jobs[1],'second_id':jobs[0]}).status_code==422
    with SessionLocal() as db:
        job=db.get(AnalysisResult,jobs[0]);job.statistics={**job.statistics,'mean':0};db.commit()
    assert client.get('/api/analysis-comparisons',params={'first_id':jobs[0],'second_id':jobs[1]}).json()['relative_delta_percent'] is None
    assert client.patch('/api/layers/'+lid,json={'name':'Public source','access':'PUB'}).status_code==200
    assert client.post(f'/api/fields/{fid}/monitoring',json={'layer_id':lid}).status_code==422
    login('FRM')
    assert client.get('/api/analysis-comparisons',params={'first_id':jobs[0],'second_id':jobs[1]}).status_code==404

def test_closing_season_serializes_against_new_work(client,login,polygon):
    user=login();_,fid=field(client,polygon)
    s=season(client,fid,harvest_date='2025-09-01',harvest_t=100)
    s=transition(client,'seasons',s,'active')
    from app import agronomy as api,agronomy_schemas as schemas
    from app.tenancy import set_context
    barrier=Barrier(2)
    def request(which):
        with SessionLocal() as db:
            actor=db.get(User,user['id']);set_context(db,actor);barrier.wait(timeout=10)
            try:
                if which=='harvest':
                    api.season_status(s['id'],schemas.SeasonStatus(status='harvested',expected_revision=s['revision']),actor,db)
                else:
                    api.create_work(s['id'],schemas.WorkInput(kind='scouting',title='Race test',planned_date=date(2025,8,1)),actor,db)
                return 200
            except HTTPException as exc:
                db.rollback();return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(request,['harvest','work']))
    assert sorted(outcomes)==[200,409]
    with SessionLocal() as db:
        current=db.get(CropSeason,s['id'])
        unfinished=db.scalar(select(FieldWork).where(FieldWork.season_id==s['id']))
        assert (current.status=='harvested' and unfinished is None) or (current.status=='active' and unfinished is not None)
