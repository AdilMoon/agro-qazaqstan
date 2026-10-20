import json
import pytest
from sqlalchemy import select, update, func
from app import main, jobs
from app.db import SessionLocal, now
from app.models import User, Layer, Membership, AnalysisResult, JobOutbox, Workspace, SchemaVersion
from app.jobs import run_analysis
from app.queueing import drain_outbox
from app.migrate import migrate
from test_api import create, raster_bytes

def upload(client, access='INT'):
    r=client.post('/api/layers/upload', files={'file':('image.tif',raster_bytes(),'image/tiff')},
        data={'name':'Private satellite','acquired_at':'2026-09-20','access':access})
    assert r.status_code==201, r.text
    return r.json()['id']

def queue(client, lid, **params):
    r=client.post('/api/analyses',json={'layer_id':lid,'index':'NDVI',**params})
    assert r.status_code==202, r.text
    return r.json()['id']

def test_private_data_isolated_across_all_reads(client,login,polygon,monkeypatch):
    login('ANL'); monkeypatch.setattr(main,'dispatch',lambda _:None)
    vector=create(client,polygon,'INT')
    lid=upload(client); jid=queue(client,lid,low_threshold=.6); run_analysis(jid)
    report=client.post('/api/reports',json={'title':'Private report','layer_ids':[lid],'format':'xlsx'}).json()
    login('FRM')
    for path in (f'/api/layers/{lid}',f'/api/layers/{lid}/export',f'/api/layers/{vector["id"]}/features',
                 f'/api/layers/{vector["id"]}/feature-page',f'/api/analyses/{jid}',
                 f'/api/analyses/{jid}/download',f'/api/analyses/{jid}/preview.png',f'/api/reports/{report["id"]}/download'):
        assert client.get(path).status_code==404,path
    assert client.get('/api/layers').json()['total']==0
    assert client.get('/api/analyses').json()==[]
    assert client.get('/api/anomalies').json()==[]
    assert client.get('/api/dashboard').json()['features']==0
    assert client.get('/api/geocode?q=Field').json()==[]
    assert client.post('/api/reports',json={'title':'Attempt','layer_ids':[lid],'format':'pdf'}).status_code==404

def test_workspace_membership_narrows_roles_and_revokes_immediately(client,login,polygon):
    owner=login('ANL')
    wid=client.post('/api/workspaces',json={'name':'Shared farm'}).json()['id']
    member=client.post(f'/api/workspaces/{wid}/members',json={'email':'frm@example.com','role':'viewer'})
    assert member.status_code==201
    client.headers['X-Workspace-ID']=wid
    layer=create(client,polygon,'INT')
    client.headers.pop('X-Workspace-ID'); login('FRM'); client.headers['X-Workspace-ID']=wid
    assert client.get('/api/layers').json()['total']==1
    assert client.post('/api/layers',json={'name':'Forbidden','geojson':polygon}).status_code==403
    assert client.get(f'/api/workspaces/{wid}/members').status_code==403
    client.headers.pop('X-Workspace-ID'); login('ANL')
    mid=member.json()['user_id']
    assert client.patch(f'/api/workspaces/{wid}/members/{mid}',json={'role':'editor'}).status_code==200
    login('FRM'); client.headers['X-Workspace-ID']=wid
    create(client,polygon,'INT')
    assert client.delete('/api/layers/'+layer['id']).status_code==403
    client.headers.pop('X-Workspace-ID'); login('ANL')
    assert client.delete(f'/api/workspaces/{wid}/members/{owner["id"]}').status_code==409
    assert client.delete(f'/api/workspaces/{wid}/members/{mid}').status_code==200
    login('FRM'); client.headers['X-Workspace-ID']=wid
    assert client.get('/api/layers').status_code==404

def test_personal_workspace_is_private_and_public_is_not_writable(client,login,polygon):
    owner=login('FRM'); personal=owner['workspace_id']
    assert client.post(f'/api/workspaces/{personal}/members',json={'email':'anl@example.com','role':'manager'}).status_code==409
    layer=create(client,polygon,'PUB')
    login('ANL')
    assert client.get('/api/layers/'+layer['id']).status_code==200
    assert client.patch('/api/layers/'+layer['id'],json={'name':'Attack','access':'PUB'}).status_code==403
    client.headers['X-Workspace-ID']=personal
    assert client.get('/api/layers').status_code==404

def test_etag_prevents_stale_edits(client,login,polygon):
    login(); layer=create(client,polygon)
    url='/api/layers/'+layer['id']
    assert client.get(url).headers['etag']=='"1"'
    assert client.patch(url,headers={'If-Match':'"1"'},json={'name':'New name','access':'INT'}).json()['revision']==2
    stale=client.patch(url,headers={'If-Match':'"1"'},json={'name':'Lost edit','access':'PUB'})
    assert stale.status_code==412
    assert client.get(url).json()['name']=='New name'
    assert client.get(url).headers['etag']=='"2"'

def test_spatial_pagination_and_finite_bounds(client,login,polygon):
    login(); polygon['features']*=3; layer=create(client,polygon)
    url='/api/layers/'+layer['id']+'/feature-page'
    first=client.get(url+'?limit=2').json()
    assert first['total']==3 and first['next_offset']==2
    last=client.get(url+'?limit=2&offset=2').json()
    assert last['next_offset'] is None and len(last['features'])==1
    assert not ({f['id'] for f in first['features']} & {f['id'] for f in last['features']})
    for bbox in ('nan,0,1,1','0,0,inf,1','-181,0,1,1','0,-91,1,1','1,1,0,0'):
        assert client.get(url,params={'bbox':bbox}).status_code==422
    assert client.get(url,params={'bbox':'0,0,1,1'}).json()['total']==0

def test_outbox_retries_broker_failure_and_claim_is_single(client,login,monkeypatch):
    login()
    def fail(_): raise ConnectionError('broker offline')
    monkeypatch.setattr(main,'dispatch',fail)
    lid=upload(client); jid=queue(client,lid)
    assert client.get('/api/analyses/'+jid).json()['status']=='queued'
    assert drain_outbox(fail)==0
    with SessionLocal() as db:
        row=db.get(JobOutbox,jid); assert row.attempts==1 and row.last_error
        row.next_attempt_at=now(); db.commit()
    calls=[]
    assert drain_outbox(lambda x:calls.append(x))==1
    assert drain_outbox(lambda x:calls.append(x))==0
    assert calls==[jid]
    run_analysis(jid); run_analysis(jid)
    with SessionLocal() as db:
        assert db.get(JobOutbox,jid) is None
        assert db.get(AnalysisResult,jid).status=='completed'

def test_idempotency_conflict_cancel_and_retry(client,login,monkeypatch):
    login(); monkeypatch.setattr(main,'dispatch',lambda _:None)
    lid=upload(client)
    body={'layer_id':lid,'index':'NDVI'}
    headers={'Idempotency-Key':'request-0001'}
    first=client.post('/api/analyses',json=body,headers=headers)
    jid=first.json()['id']
    assert client.post('/api/analyses',json=body,headers=headers).json()['id']==jid
    assert client.post('/api/analyses',json={**body,'index':'EVI'},headers=headers).status_code==409
    assert client.post('/api/analyses',json=body,headers={'Idempotency-Key':'bad'}).status_code==422
    assert client.post(f'/api/analyses/{jid}/cancel').json()['status']=='cancelled'
    run_analysis(jid)
    assert client.get('/api/analyses/'+jid).json()['status']=='cancelled'
    assert client.post(f'/api/analyses/{jid}/cancel').status_code==200
    retry=client.post(f'/api/analyses/{jid}/retry',headers={'Idempotency-Key':'retry-000001'})
    assert retry.status_code==202 and retry.json()['id']!=jid
    run_analysis(retry.json()['id'])
    assert client.post('/api/analyses/'+retry.json()['id']+'/cancel').status_code==409

def test_running_cancellation_cannot_resurrect_job(client,login,monkeypatch):
    login(); monkeypatch.setattr(main,'dispatch',lambda _:None)
    jid=queue(client,upload(client))
    original=jobs.spectral_index
    def cancel_during_calculation(*args):
        assert client.post(f'/api/analyses/{jid}/cancel').status_code==200
        return original(*args)
    monkeypatch.setattr(jobs,'spectral_index',cancel_during_calculation)
    run_analysis(jid)
    job=client.get('/api/analyses/'+jid).json()
    assert job['status']=='cancelled'
    assert client.get(f'/api/analyses/{jid}/download').status_code==409
    from app.config import DATA
    assert not (DATA/'results'/f'{jid}.tif').exists()

def test_aoi_masks_pixels_and_requires_matching_baseline(client,login,monkeypatch):
    login(); monkeypatch.setattr(main,'dispatch',lambda _:None)
    lid=upload(client)
    aoi={'type':'Polygon','coordinates':[[[69,51],[69.5,51],[69.5,52],[69,52],[69,51]]]}
    jid=queue(client,lid,aoi=aoi); run_analysis(jid)
    stats=client.get('/api/analyses/'+jid).json()['statistics']
    assert stats['valid_pixels']==127 and stats['mean']==pytest.approx(.5)
    assert stats['scope']=='aoi' and stats['pixel_rule']=='pixel_center'
    assert client.post('/api/analyses',json={'layer_id':lid,'index':'NDVI','baseline_id':jid}).status_code==422
    assert client.post('/api/analyses',json={'layer_id':lid,'index':'NDVI','baseline_id':jid,'aoi':aoi}).status_code==202
    assert client.post('/api/analyses',json={'layer_id':lid,'index':'NDVI','aoi':{'type':'Point','coordinates':[69,51]}}).status_code==422

def test_session_revocation_and_request_ids(client,login):
    login()
    first=client.get('/api/auth/sessions').json()
    assert len(first)==1 and first[0]['current']
    first_id=first[0]['id']
    login()
    rows=client.get('/api/auth/sessions').json()
    assert len(rows)==2
    assert client.delete('/api/auth/sessions/'+first_id).status_code==200
    response=client.get('/api/auth/me')
    assert len(response.headers['x-request-id'])==36
    current=client.get('/api/auth/sessions').json()[0]['id']
    assert client.delete('/api/auth/sessions/'+current).status_code==200
    assert client.get('/api/auth/me').json()['user'] is None

def test_migration_is_repeatable_and_backfills_legacy_ownership():
    with SessionLocal() as db:
        user=db.scalar(select(User).where(User.role=='ANL'))
        legacy=Layer(code='LEGACY-001',name='Private legacy',owner_id=user.id,access='INT')
        db.add(legacy);db.flush(); lid=legacy.id
        pending=AnalysisResult(code='LEGACY-ANL-001',layer_id=lid,owner_id=user.id,index_name='NDVI',status='queued')
        db.add(pending);db.commit(); jid=pending.id
    migrate(); migrate()
    with SessionLocal() as db:
        layer=db.get(Layer,lid)
        assert layer.workspace_id is not None and layer.revision==1
        assert db.get(Membership,(layer.workspace_id,layer.owner_id)).role=='owner'
        assert db.scalar(select(func.count()).select_from(Workspace))==4
        assert db.get(SchemaVersion,3) and db.get(SchemaVersion,4)
        assert db.get(JobOutbox,jid) is not None

def test_health_queue_and_authorized_xyz_tiles(client,login,monkeypatch):
    import io
    from PIL import Image
    assert client.get('/api/health/live').json()['status']=='ok'
    assert client.get('/api/health/ready').json()['status']=='ready'
    assert client.get('/api/operations/queue').status_code==401
    login(); monkeypatch.setattr(main,'dispatch',lambda _:None)
    lid=upload(client); jid=queue(client,lid); run_analysis(jid)
    response=client.get(f'/api/analyses/{jid}/tiles/0/0/0.png')
    assert response.status_code==200 and Image.open(io.BytesIO(response.content)).size==(256,256)
    assert client.get(f'/api/analyses/{jid}/tiles/1/9/0.png').status_code==422
    login('FRM')
    assert client.get(f'/api/analyses/{jid}/tiles/0/0/0.png').status_code==404
    assert client.get('/api/operations/queue').status_code==403
    login('ADM')
    assert client.get('/api/operations/queue').json()['jobs_by_status']['completed']==1

def test_readiness_reports_broker_failure(client,monkeypatch):
    from app import config
    import redis
    monkeypatch.setattr(config,'REDIS_URL','redis://invalid.example:6379')
    def unavailable(*args,**kwargs): raise redis.ConnectionError('secret internal hostname')
    monkeypatch.setattr(redis.Redis,'from_url',unavailable)
    response=client.get('/api/health/ready')
    assert response.status_code==503
    assert response.json()['checks']['broker']=='unavailable'
    assert 'secret' not in response.text

def test_password_recovery_single_use_revokes_sessions(client,login):
    from app.config import DATA
    from email import policy, message_from_string
    import re
    user=login()
    r=client.post('/api/auth/forgot-password',json={'email':'anl@example.com'})
    absent=client.post('/api/auth/forgot-password',json={'email':'missing@example.com'})
    assert r.status_code==absent.status_code==202 and r.json()==absent.json()
    content=message_from_string((DATA/'outbox'/f'{user["id"]}-reset.eml').read_text(encoding='utf-8'),policy=policy.default).get_content()
    token=re.search(r'reset=([A-Za-z0-9_-]+)',content).group(1)
    body={'token':token,'password':'NewRecoveredPass123!'}
    assert client.post('/api/auth/reset-password',json=body).status_code==200
    assert client.get('/api/auth/me').json()['user'] is None
    assert client.post('/api/auth/reset-password',json=body).status_code==400
    assert client.post('/api/auth/login',json={'email':'anl@example.com','password':'TestingPassword123!'}).status_code==401
    assert client.post('/api/auth/login',json={'email':'anl@example.com','password':body['password']}).status_code==200

def test_recovery_rotation_expiry_and_manual_change(client,login):
    from app.models import PasswordReset
    from app.config import DATA
    from app.auth import digest
    from datetime import timedelta
    from email import policy,message_from_string
    import re
    user=login()
    def issue():
        assert client.post('/api/auth/forgot-password',json={'email':'anl@example.com'}).status_code==202
        content=message_from_string((DATA/'outbox'/f'{user["id"]}-reset.eml').read_text(encoding='utf-8'),policy=policy.default).get_content()
        return re.search(r'reset=([A-Za-z0-9_-]+)',content).group(1)
    first=issue(); second=issue()
    assert client.post('/api/auth/reset-password',json={'token':first,'password':'RecoveredPass123!'}).status_code==400
    with SessionLocal() as db:
        db.get(PasswordReset,digest(second)).expires_at=now()-timedelta(minutes=1);db.commit()
    assert client.post('/api/auth/reset-password',json={'token':second,'password':'RecoveredPass123!'}).status_code==400
    third=issue()
    assert client.post('/api/profile/password',json={'current_password':'TestingPassword123!','new_password':'ManualChange123!'}).status_code==200
    assert client.post('/api/auth/reset-password',json={'token':third,'password':'RecoveredPass123!'}).status_code==400

def test_report_excludes_aoi_and_escapes_formula_title(client,login,monkeypatch):
    import io
    from openpyxl import load_workbook
    login(); monkeypatch.setattr(main,'dispatch',lambda _:None)
    lid=upload(client)
    aoi={'type':'Polygon','coordinates':[[[69,51],[69.5,51],[69.5,52],[69,52],[69,51]]]}
    jid=queue(client,lid,aoi=aoi); run_analysis(jid)
    response=client.post('/api/reports',json={'title':'=1+1','layer_ids':[lid],'format':'xlsx'})
    assert response.status_code==201,response.text
    content=client.get('/api/reports/'+response.json()['id']+'/download').content
    book=load_workbook(io.BytesIO(content))
    assert book['Monitoring']['A1'].data_type=='s'
    assert book['Monitoring']['A1'].value=="'=1+1"
    assert book['Monitoring']['F4'].value is None
    assert 'AOI' in book['Notes']['B1'].value

def test_spreadsheet_escaping_handles_whitespace_and_control_characters():
    from app.reports import spreadsheet_value
    assert spreadsheet_value('  =1+1').startswith("'")
    assert spreadsheet_value('@SUM(A1)')=="'@SUM(A1)"
    assert spreadsheet_value('Field'+chr(0)+'name')=='Fieldname'
    assert spreadsheet_value(0.5)==0.5
