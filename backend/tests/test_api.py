import io
import json
import re
from pathlib import Path
import numpy as np
import pytest
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from sqlalchemy import select
from app import main
from app.config import DATA
from app.db import SessionLocal
from app.models import User, Layer, Feature, AnalysisResult
from app.jobs import run_analysis

def create(client,polygon,access='PUB'):
    response=client.post('/api/layers',json={'name':'Test field','geojson':polygon,'access':access})
    assert response.status_code==201,response.text
    return response.json()

def test_guest_and_csrf(client,login,polygon):
    assert client.get('/api/health').json()['status']=='ok'
    assert client.post('/api/layers',json={'name':'Test','geojson':polygon}).status_code==401
    login(); csrf=client.headers.pop('X-CSRF-Token')
    assert client.post('/api/layers',json={'name':'Test','geojson':polygon}).status_code==403
    client.headers['X-CSRF-Token']=csrf
    assert client.post('/api/auth/logout',headers={'Origin':'https://evil.example'}).status_code==403
    assert client.post('/api/auth/logout').status_code==200
    assert client.get('/api/auth/me').json()['user'] is None

def test_rbac_and_code_immutable(client,login,polygon):
    login('ADM'); layer=create(client,polygon,'CONF')
    assert re.fullmatch(r'LYR-VEC-\d{8}-\d{3}',layer['code'])
    login('ANL')
    assert client.get(f'/api/layers/{layer["id"]}/features').status_code==404
    assert not client.get('/api/layers').json()['items']
    assert client.get('/api/audit').status_code==403
    assert client.post('/api/layers',json={'name':'Test','geojson':polygon,'access':'CONF'}).status_code==403
    login('ADM'); users=client.get('/api/users').json(); farmer=next(u for u in users if u['role']=='FRM')
    changed=client.patch('/api/users/'+farmer['id'],json={'role':'ANL','active':True})
    assert changed.json()['code']==farmer['code']

def test_vector_roundtrip_edit_delete(client,login,polygon):
    login('FRM'); layer=create(client,polygon)
    lid=layer['id']; assert layer['area_ha']>70
    response=client.get(f'/api/layers/{lid}/features'); assert response.json()['features'][0]['properties']['land_class']==100
    assert client.get(f'/api/layers/{lid}/features?bbox=0,0,1,1').json()['features']==[]
    assert client.get(f'/api/layers/{lid}/features?bbox=invalid').status_code==422
    assert client.patch('/api/layers/'+lid,json={'name':'Updated','access':'INT','description':'Metadata'}).json()['code']==layer['code']
    assert client.get(f'/api/layers/{lid}/export').json()['type']=='FeatureCollection'
    assert client.delete('/api/layers/'+lid).status_code==200
    assert client.get('/api/layers/'+lid).status_code==404

def test_other_farmer_cannot_modify(client,login,polygon):
    login('ANL'); layer=create(client,polygon)
    login('FRM')
    assert client.delete('/api/layers/'+layer['id']).status_code==403
    assert client.post('/api/analyses',json={'layer_id':layer['id'],'index':'NDVI'}).status_code==403

def test_validation_and_upload(client,login,polygon):
    login()
    broken=json.loads(json.dumps(polygon)); broken['features'][0]['geometry']['coordinates'][0][0]=[200,51]
    assert client.post('/api/layers',json={'name':'Bad','geojson':broken}).status_code==422
    assert client.post('/api/layers/upload',files={'file':('field.geojson',json.dumps(polygon),'application/json')},data={'name':'Uploaded','acquired_at':'2026-09-20'}).status_code==201
    assert client.post('/api/layers/upload',files={'file':('file.exe',b'abc')},data={'name':'Bad','acquired_at':'2026-09-20'}).status_code==422
    assert client.get('/api/geocode?q=Астана').json()[0]['center']==[71.43,51.13]

def raster_bytes():
    with MemoryFile() as f:
        with f.open(driver='GTiff',width=16,height=16,count=4,dtype='float32',crs='EPSG:4326',transform=from_bounds(69,51,70,52,16,16),nodata=-9999) as ds:
            data=np.stack([np.full((16,16),v,dtype='float32') for v in [.1,.2,.2,.6]])
            data[:,0,0]=-9999; ds.write(data)
        return f.read()

def test_raster_analysis_cog_and_preview(client,login,monkeypatch):
    login(); monkeypatch.setattr(main,'dispatch',lambda job_id:None)
    result=client.post('/api/layers/upload',files={'file':('image.tif',raster_bytes(),'image/tiff')},data={'name':'Raster','acquired_at':'2026-09-20','access':'PUB'})
    assert result.status_code==201,result.text
    lid=result.json()['id']
    queued=client.post('/api/analyses',json={'layer_id':lid,'index':'NDVI','low_threshold':.6})
    assert queued.status_code==202,queued.text
    jid=queued.json()['id']; run_analysis(jid); run_analysis(jid)
    job=client.get('/api/analyses/'+jid).json()
    assert job['status']=='completed',job
    assert job['statistics']['mean']==pytest.approx(.5)
    assert job['statistics']['valid_pixels']==255
    assert client.get(f'/api/analyses/{jid}/preview.png').content.startswith(b'\x89PNG')
    result=client.get(f'/api/analyses/{jid}/download')
    with MemoryFile(result.content) as f:
        with f.open() as raster:
            assert raster.tags(ns='IMAGE_STRUCTURE').get('LAYOUT')=='COG'
    assert client.get('/api/anomalies').json()[0]['severity']=='medium'
    anomaly=client.get('/api/anomalies').json()[0]
    assert client.patch('/api/anomalies/'+anomaly['id']+'/acknowledge').status_code==200
    assert client.get('/api/dashboard').json()['ndvi']==pytest.approx(.5)
    assert client.delete('/api/layers/'+lid).status_code==409

@pytest.mark.parametrize('format',['pdf','xlsx'])
def test_reports(client,login,polygon,format):
    login('FRM'); layer=create(client,polygon)
    result=client.post('/api/reports',json={'title':'Қазақстан есебі','layer_ids':[layer['id']],'format':format})
    assert result.status_code==201,result.text
    download=client.get('/api/reports/'+result.json()['id']+'/download')
    assert download.content.startswith(b'%PDF' if format=='pdf' else b'PK')
    login('ANL')
    assert client.get('/api/reports/'+result.json()['id']+'/download').status_code==404

def test_registration_verification_profile(client):
    response=client.post('/api/auth/register',json={'name':'New Farmer','email':'new@example.com','password':'NewFarmerPass123!'})
    assert response.status_code==201,response.text
    assert client.post('/api/auth/login',json={'email':'new@example.com','password':'NewFarmerPass123!'}).status_code==403
    mail=next((DATA/'outbox').glob('*.eml')).read_text()
    # EmailMessage may encode/fold text; decode it as an email.
    import email
    from email import policy
    content=email.message_from_string(mail,policy=policy.default).get_content()
    token=re.search(r'verify=([A-Za-z0-9_-]+)',content).group(1)
    assert client.post('/api/auth/verify',json={'token':token}).status_code==200
    assert client.post('/api/auth/verify',json={'token':token}).status_code==400
    session=client.post('/api/auth/login',json={'email':'new@example.com','password':'NewFarmerPass123!'}).json()
    client.headers['X-CSRF-Token']=session['csrf']
    assert client.patch('/api/profile',json={'name':'Updated Farmer'}).json()['name']=='Updated Farmer'
    assert client.post('/api/profile/password',json={'current_password':'NewFarmerPass123!','new_password':'ChangedPassword123!'}).status_code==200
    assert client.get('/api/auth/me').json()['user'] is None

def test_invalid_login_and_limits(client):
    for _ in range(15): assert client.post('/api/auth/login',json={'email':'bad@example.com','password':'bad'}).status_code==401
    assert client.post('/api/auth/login',json={'email':'bad@example.com','password':'bad'}).status_code==429
