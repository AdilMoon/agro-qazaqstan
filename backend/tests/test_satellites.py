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
    preview_url='/api/satellites/layers/'+layer['id']+'/preview.png'
    assert client.get(preview_url).status_code==404
    client.cookies.clear()
    assert client.get(preview_url).status_code==404
    with SessionLocal() as db:
        db.get(Layer,layer['id']).access='PUB'
        db.commit()
    public=client.get(preview_url)
    assert public.status_code==200 and public.content.startswith(b'\x89PNG\r\n\x1a\n')
    assert 'no-store' in public.headers['cache-control']
    login('FRM')
    assert client.get(preview_url).status_code==200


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


def thumbnail_scene():
    item=scene()
    item['assets']['thumbnail']={'href':item['assets']['red']['href'].replace('red.tif','L2A_PVI.jpg')}
    return item


def test_thumbnail_allowlist_and_scene_identity():
    item=thumbnail_scene()
    url=item['assets']['thumbnail']['href']
    assert sat.thumbnail_url(item,ID)==url
    for invalid in ['file:///etc/passwd','https://127.0.0.1/image.jpg',url+'?x=1',url+'#x',
        url.replace(sat.ASSET_HOST,sat.ASSET_HOST+'.evil.com'),url.replace('/42/','/../'),
        url.replace('/L2A_PVI.jpg','/%2e%2e/L2A_PVI.jpg'),url.replace(ID,'other-scene')]:
        item['assets']['thumbnail']['href']=invalid
        with pytest.raises(HTTPException) as exc: sat.thumbnail_url(item,ID)
        assert exc.value.status_code==502
    with pytest.raises(HTTPException) as exc: sat.thumbnail_url(scene(),ID)
    assert exc.value.status_code==404
    with pytest.raises(HTTPException): sat.thumbnail_url(thumbnail_scene(),'different')
    with pytest.raises(HTTPException): sat.thumbnail_url(thumbnail_scene()|{'collection':'other'},ID)


def test_scene_preview_requires_login_and_does_not_import(client,login,monkeypatch):
    calls=[]
    monkeypatch.setattr(sat,'provider_json',lambda path:(calls.append(path) or thumbnail_scene()))
    monkeypatch.setattr(sat,'fetch_thumbnail',lambda url:b'jpeg-preview')
    url='/api/satellites/scenes/'+ID+'/preview.jpg'
    assert client.get(url).status_code==401 and not calls
    login('GST')
    assert client.get(url).status_code==403 and not calls
    login('FRM')
    assert client.get('/api/satellites/scenes/not-a-scene/preview.jpg').status_code==422 and not calls
    response=client.get(url)
    assert response.status_code==200 and response.content==b'jpeg-preview'
    assert response.headers['content-type']=='image/jpeg'
    assert 'no-store' in response.headers['cache-control']
    assert calls==['/collections/'+sat.COLLECTION+'/items/'+ID]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Layer))==0
        assert db.scalar(select(func.count()).select_from(RasterDataset))==0


def test_thumbnail_download_is_bounded_and_rejects_redirects(monkeypatch):
    import io
    import httpx
    from PIL import Image
    real_client=httpx.Client
    image=io.BytesIO();Image.new('RGB',(1200,600),(20,80,30)).save(image,format='JPEG')
    state={'status':200,'body':image.getvalue(),'headers':{'Content-Type':'image/jpeg'}}
    requests=[]
    def handler(request):
        requests.append(str(request.url))
        return httpx.Response(state['status'],content=state['body'],headers=state['headers'])
    def factory(**kwargs):
        assert kwargs['follow_redirects'] is False
        return real_client(transport=httpx.MockTransport(handler),**kwargs)
    monkeypatch.setattr(sat.httpx,'Client',factory)
    url=sat.thumbnail_url(thumbnail_scene(),ID)
    with Image.open(io.BytesIO(sat.fetch_thumbnail(url))) as result:
        assert result.format=='JPEG' and result.size==(1024,512)
    for status,body,expected in [(200,b'x'*2_000_001,502),(200,b'<html>error</html>',502),
        (404,b'',404),(503,b'',503),(302,b'',503)]:
        state.update(status=status,body=body,headers={'Location':'https://127.0.0.1/secret'})
        with pytest.raises(HTTPException) as exc: sat.fetch_thumbnail(url)
        assert exc.value.status_code==expected
    large=io.BytesIO();Image.new('RGB',(2001,2000)).save(large,format='JPEG')
    state.update(status=200,body=large.getvalue())
    with pytest.raises(HTTPException) as exc: sat.fetch_thumbnail(url)
    assert exc.value.status_code==502
    assert set(requests)=={url}
