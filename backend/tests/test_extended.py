import io
import zipfile
from datetime import timedelta
import pytest
import shapefile
from pyproj import CRS
from fastapi import HTTPException
from app.geo import read_shapefile,validate_geojson
from app.jobs import recover_stale_jobs,run_analysis
from app.db import SessionLocal,now
from app.models import User,Layer,AnalysisResult
from app.services import code,dated
from sqlalchemy import select

def test_shapefile_reprojection():
    shp,shx,dbf=io.BytesIO(),io.BytesIO(),io.BytesIO()
    writer=shapefile.Writer(shp=shp,shx=shx,dbf=dbf)
    writer.field('name','C')
    writer.poly([[[69,51],[69,51.01],[69.01,51.01],[69.01,51],[69,51]]])
    writer.record('Test field');writer.close()
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z:
        for ext,data in [('.shp',shp.getvalue()),('.shx',shx.getvalue()),('.dbf',dbf.getvalue()),('.prj',CRS.from_epsg(4326).to_wkt().encode())]:
            z.writestr('field'+ext,data)
    geo=read_shapefile(archive.getvalue())
    assert validate_geojson(geo)[0]['area_ha']>70
    with pytest.raises(HTTPException): read_shapefile(b'not a zip')

def test_stale_worker_and_failed_raster():
    with SessionLocal() as db:
        owner=db.scalar(select(User).where(User.role=='ANL'))
        layer=Layer(code=code(db,dated('LYR-RST')),name='Missing raster',kind='RST',access='PUB',owner_id=owner.id)
        db.add(layer);db.flush()
        stale=AnalysisResult(code=code(db,dated('ANL-NDVI')),layer_id=layer.id,owner_id=owner.id,index_name='NDVI',status='running',heartbeat_at=now()-timedelta(hours=1))
        broken=AnalysisResult(code=code(db,dated('ANL-EVI')),layer_id=layer.id,owner_id=owner.id,index_name='EVI',status='queued')
        db.add_all([stale,broken]);db.commit();sid,bid=stale.id,broken.id
    recover_stale_jobs();run_analysis(bid)
    with SessionLocal() as db:
        assert db.get(AnalysisResult,sid).status=='failed'
        assert db.get(AnalysisResult,bid).status=='failed'

def test_geoserver_unconfigured(client,login,polygon):
    login('ADM')
    response=client.post('/api/layers',json={'name':'Public','geojson':polygon,'access':'PUB'})
    assert client.post('/api/layers/'+response.json()['id']+'/publish').status_code==503
