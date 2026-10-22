import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app import config
from app.db import SessionLocal
from app.cloud_models import CloudFile
from app.storage import save_file, read_file, size_of, delete_file, open_raster


def test_file_survives_local_file_removal_and_new_session(monkeypatch, tmp_path):
    monkeypatch.setattr(config, 'SERVERLESS', True)
    path=tmp_path/'source.bin'; path.write_bytes(b'cloud payload')
    with SessionLocal() as db:
        reference=save_file(db,path)
        db.commit()
    assert not path.exists()
    assert read_file(reference)==b'cloud payload'
    assert size_of(reference)==13
    with SessionLocal() as db:
        delete_file(db,reference); db.commit()
    assert size_of(reference) is None
    with pytest.raises(HTTPException) as missing: read_file(reference)
    assert missing.value.status_code==410


def test_storage_quota_and_rollback(monkeypatch,tmp_path):
    monkeypatch.setattr(config,'SERVERLESS',True)
    monkeypatch.setattr(config,'CLOUD_STORAGE_BYTES',5)
    path=tmp_path/'large.bin'; path.write_bytes(b'123456')
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as quota: save_file(db,path)
        assert quota.value.status_code==507
        db.rollback()
    assert path.exists()
    path.write_bytes(b'123')
    with SessionLocal() as db:
        reference=save_file(db,path); db.rollback()
    assert size_of(reference) is None
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(CloudFile))==0


def test_cloud_refuses_unmigrated_local_paths(monkeypatch,tmp_path):
    monkeypatch.setattr(config,'SERVERLESS',True)
    path=tmp_path/'private.txt'; path.write_bytes(b'private')
    with pytest.raises(HTTPException): read_file(str(path))
    assert size_of(str(path)) is None


def test_cloud_raster_remains_readable(monkeypatch,tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    monkeypatch.setattr(config,'SERVERLESS',True)
    path=tmp_path/'source.tif'
    with rasterio.open(path,'w',driver='GTiff',width=8,height=8,count=1,dtype='uint8',crs='EPSG:4326',transform=from_origin(69,51,.01,.01)) as output:
        output.write(np.full((1,8,8),42,dtype='uint8'))
    with SessionLocal() as db:
        reference=save_file(db,path); db.commit()
    with open_raster(reference) as raster:
        assert raster.read(1).mean()==42


def test_analysis_and_reports_persist_in_cloud(client,login,monkeypatch,tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from app import jobs
    from app.models import AnalysisResult, RasterDataset
    login('ANL')
    monkeypatch.setattr(config,'SERVERLESS',True)
    monkeypatch.setattr(jobs,'SERVERLESS',True)
    monkeypatch.setattr(config,'MAX_UPLOAD',4*1024*1024)
    path=tmp_path/'upload.tif'
    stack=np.full((4,32,32),.1,dtype='float32'); stack[3]=.5
    with rasterio.open(path,'w',driver='GTiff',width=32,height=32,count=4,dtype='float32',crs='EPSG:4326',transform=from_origin(69,51,.001,.001)) as output:
        output.write(stack)
    uploaded=client.post('/api/layers/upload',files={'file':('source.tif',path.read_bytes(),'image/tiff')},data={'name':'Cloud raster','acquired_at':'2026-09-01','scale':'1'})
    assert uploaded.status_code==201,uploaded.text
    layer_id=uploaded.json()['id']
    result=client.post('/api/analyses',json={'layer_id':layer_id,'index':'NDVI'})
    assert result.status_code==202,result.text
    assert result.json()['status']=='completed'
    assert abs(result.json()['statistics']['mean']-2/3)<.001
    job_id=result.json()['id']
    with SessionLocal() as db:
        assert db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer_id)).path.startswith('dbfile:')
        assert db.get(AnalysisResult,job_id).output_path.startswith('dbfile:')
    assert client.get(f'/api/analyses/{job_id}/preview.png').status_code==200
    assert client.get(f'/api/analyses/{job_id}/download').status_code==200
    report=client.post('/api/reports',json={'title':'Қазақстан — бұлттық есеп','format':'pdf','layer_ids':[layer_id]})
    assert report.status_code==201,report.text
    downloaded=client.get('/api/reports/'+report.json()['id']+'/download')
    assert downloaded.status_code==200
    assert downloaded.content.startswith(b'%PDF')
    client.post('/api/auth/logout')
    assert client.get(f'/api/analyses/{job_id}/download').status_code in (403,404)
