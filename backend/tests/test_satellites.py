from pathlib import Path
import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app import satellites as sat
from app.db import SessionLocal
from app.models import Layer, RasterDataset

ID='S2A_T42UWB_20260930T063319_L2A'
BBOX=[69.3,51,69.31,51.01]


def scene():
    return {'id':ID,'collection':sat.COLLECTION,'bbox':[69,50,70,52],
        'geometry':{'type':'Polygon','coordinates':[[[69,50],[70,50],[70,52],[69,52],[69,50]]]},
        'properties':{'datetime':'2026-09-30T06:35:00Z','eo:cloud_cover':3,'proj:epsg':32642},
        'assets':{k:{'href':f'https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/42/U/WB/2026/9/{ID}/{k}.tif',
            'raster:bands':[{'scale':.0001,'offset':-.1}]} for k in (*sat.BANDS,'scl')}}


def test_search_validation_and_provider_failure(client,login,monkeypatch):
    login()
    body={'bbox':BBOX,'date_from':'2026-09-01','date_to':'2026-09-30'}
    seen=[]
    monkeypatch.setattr(sat,'provider_json',lambda path,params:(seen.append(params) or {'features':[scene()],'links':[{'rel':'next'}]}))
    result=client.post('/api/satellites/search',json=body)
    assert result.status_code==200,result.text
    assert result.json()['items'][0]['id']==ID and result.json()['more_available']
    assert 'eo:cloud_cover' in seen[0]['query']
    for changes in [{'bbox':[69,51,72,54]},{'date_to':'2026-08-01'},{'cloud_cover':101},{'limit':100},{'url':'https://example.com'}]:
        assert client.post('/api/satellites/search',json=body|changes).status_code==422
    def unavailable(*args,**kwargs): raise HTTPException(503,'Unavailable')
    monkeypatch.setattr(sat,'provider_json',unavailable)
    assert client.post('/api/satellites/search',json=body).status_code==503


def test_reflectance_offset_and_scl_mask(tmp_path,monkeypatch):
    import rasterio
    def pixels(asset,crs,transform,width,height):
        out=np.full((height,width),4 if '/scl.tif' in asset['href'] else 2000,dtype='float32')
        if '/scl.tif' in asset['href']: out[:height//2]=9
        return out
    monkeypatch.setattr(sat,'read_asset',pixels)
    path=tmp_path/'crop.tif'
    info=sat.download_crop(scene(),BBOX,path)
    assert 45<info['clear_percent']<55
    with rasterio.open(path) as src:
        values=src.read(1,masked=True)
        assert np.allclose(values.compressed(),.1)
        assert np.ma.getmaskarray(values).any() and src.count==4 and src.res[0]==20
    assert not path.with_suffix('.work.tif').exists()


def test_asset_allowlist():
    for url in ['file:///etc/passwd','https://127.0.0.1/test.tif',
        'https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com.evil.com/sentinel-2-c1-l2a/test.tif',
        'https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/../test.tif']:
        with pytest.raises(HTTPException): sat.asset_url({'href':url})
    assert sat.asset_url(scene()['assets']['red']).endswith('/red.tif')


def test_unusable_reflectance_rejected_without_output(tmp_path,monkeypatch):
    # DN 500 with scale .0001 and offset -.1 is negative reflectance.
    monkeypatch.setattr(sat,'read_asset',lambda asset,crs,transform,width,height:
        np.full((height,width),4 if '/scl.tif' in asset['href'] else 500,dtype='float32'))
    path=tmp_path/'invalid.tif'
    with pytest.raises(HTTPException) as error:
        sat.download_crop(scene(),BBOX,path)
    assert error.value.status_code==422 and not path.exists()


def test_import_dedup_isolation_and_preview(client,login,monkeypatch):
    login()
    monkeypatch.setattr(sat,'provider_json',lambda *a,**kw:scene())
    monkeypatch.setattr(sat,'read_asset',lambda asset,crs,transform,width,height:np.full((height,width),4 if '/scl.tif' in asset['href'] else 2000,dtype='float32'))
    body={'bbox':BBOX,'item_id':ID,'region':'Ақмола'}
    a=client.post('/api/satellites/imports',json=body)
    assert a.status_code==200,a.text
    layer=a.json()['layer'];assert not layer['demo'] and layer['access']=='INT'
    assert layer['metadata']['clear_percent']==100
    b=client.post('/api/satellites/imports',json=body)
    assert b.json()['already_imported'] and b.json()['layer']['id']==layer['id']
    assert client.get('/api/satellites/layers/'+layer['id']+'/preview.png').headers['content-type']=='image/png'
    login('FRM')
    assert client.get('/api/satellites/layers/'+layer['id']+'/preview.png').status_code==404
    other=client.post('/api/satellites/imports',json=body)
    assert other.status_code==200 and other.json()['layer']['id']!=layer['id']
    login('GST')
    assert client.post('/api/satellites/imports',json=body).status_code==403


def test_failed_import_rolls_back_and_cleans_file(client,login,monkeypatch):
    login();monkeypatch.setattr(sat,'provider_json',lambda *a,**kw:scene())
    paths=[]
    def fail(item,bbox,path):
        paths.append(path);path.write_bytes(b'incomplete');raise RuntimeError('network failure')
    monkeypatch.setattr(sat,'download_crop',fail)
    assert client.post('/api/satellites/imports',json={'bbox':BBOX,'item_id':ID}).status_code==502
    assert paths and not paths[0].exists()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(RasterDataset))==0
        assert db.scalar(select(func.count()).select_from(Layer))==0
    assert client.post('/api/satellites/imports',json={'bbox':BBOX,'item_id':'../../secrets'}).status_code==422
