import csv
import io
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Layer, RasterDataset, AnalysisResult

def pair(client, login, access='INT'):
    user=login()
    ids=[]
    with SessionLocal() as db:
        for n, day in enumerate(['2026-06-01','2026-07-01']):
            layer=Layer(code=f'LYR-RST-COMP-{n}',name='Comparison source',kind='RST',access=access,
                owner_id=user['id'],workspace_id=user['workspace_id'],demo=n==0)
            db.add(layer);db.flush()
            db.add(RasterDataset(layer_id=layer.id,path='unused.tif',bands={'red':1,'nir':2},
                bounds=[69,51,70,52],crs='EPSG:4326',acquired_at=day))
            job=AnalysisResult(code=f'ANL-NDVI-COMP-{n}',layer_id=layer.id,owner_id=user['id'],
                index_name='NDVI',status='completed',progress=100,parameters={'low_threshold':.2},
                statistics={'mean':.2+n*.1,'valid_pixels':100+n*50,'low_percent':20-n*5})
            db.add(job);db.flush();ids.append(job.id)
        db.commit()
    return {'first_id':ids[0],'second_id':ids[1]}

def edit(job_id, **changes):
    with SessionLocal() as db:
        job=db.get(AnalysisResult,job_id)
        for key,value in changes.items():setattr(job,key,value)
        db.commit()

def test_comparison_diagnostics_and_schema(client,login):
    query=pair(client,login)
    response=client.get('/api/analysis-comparisons',params=query)
    assert response.status_code==200,response.text
    result=response.json()
    assert result['mean_delta']==.1 and result['relative_delta_percent']==50
    assert result['days_between']==30 and result['valid_pixels_delta_percent']==50
    assert result['low_percent_delta']==-5
    assert result['scope']=='whole_layer'
    assert result['warnings']==['synthetic_data','coverage_changed']
    assert result['first']['low_threshold']==.2 and result['first']['demo'] is True
    schemas=client.get('/api/openapi.json').json()['components']['schemas']
    assert 'ComparisonResult' in schemas
    assert client.get('/api/analyses/'+query['first_id']).json()['owner_id']

def test_zero_negative_baseline_and_threshold_difference(client,login):
    query=pair(client,login)
    edit(query['first_id'],statistics={'mean':0,'valid_pixels':0,'low_percent':0})
    edit(query['second_id'],parameters={'low_threshold':.3})
    result=client.get('/api/analysis-comparisons',params=query).json()
    assert result['relative_delta_percent'] is None
    assert result['low_percent_delta'] is None
    assert result['valid_pixels_delta_percent'] is None
    assert {'different_low_thresholds','coverage_unavailable','zero_baseline'} <= set(result['warnings'])
    edit(query['first_id'],statistics={'mean':-.2,'valid_pixels':100})
    result=client.get('/api/analysis-comparisons',params=query).json()
    assert result['relative_delta_percent']==250
    assert result['first']['low_percent'] is None

def test_comparison_rejects_incompatible_and_invalid_data(client,login):
    query=pair(client,login)
    assert client.get('/api/analysis-comparisons',params={**query,'second_id':query['first_id']}).status_code==422
    assert client.get('/api/analysis-comparisons',params={'first_id':query['second_id'],'second_id':query['first_id']}).status_code==422
    edit(query['second_id'],index_name='NDWI')
    assert client.get('/api/analysis-comparisons',params=query).status_code==422
    edit(query['second_id'],index_name='NDVI',parameters={'all_touched':True})
    assert client.get('/api/analysis-comparisons',params=query).status_code==422
    edit(query['second_id'],parameters={},statistics={'mean':True})
    assert client.get('/api/analysis-comparisons',params=query).status_code==409
    edit(query['second_id'],statistics={'mean':.3})
    with SessionLocal() as db:
        job=db.get(AnalysisResult,query['second_id'])
        raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==job.layer_id))
        raster.bounds=[69,51,71,52];db.commit()
    assert client.get('/api/analysis-comparisons',params=query).status_code==422
    with SessionLocal() as db:
        raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==job.layer_id))
        raster.bounds=[69,51,70,52];raster.acquired_at='invalid';db.commit()
    assert client.get('/api/analysis-comparisons',params=query).status_code==409
    edit(query['second_id'],status='cancelled')
    assert client.get('/api/analysis-comparisons',params=query).status_code==409

def test_comparison_export_and_access_control(client,login):
    query=pair(client,login)
    edit(query['first_id'],code='=HYPERLINK("https://example.invalid")')
    response=client.get('/api/analysis-comparisons/export',params=query)
    assert response.status_code==200
    assert response.content.startswith(b'\xef\xbb\xbf')
    assert response.headers['cache-control']=='no-store'
    rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
    assert rows[1][1].startswith("'=")
    assert next(row for row in rows if row[0]=='low_percent')[3]=='-5.0'
    assert any(row[0]=='limitations' and 'Not pixelwise' in row[1] for row in rows)
    login('FRM')
    for endpoint in ['/api/analysis-comparisons','/api/analysis-comparisons/export']:
        assert client.get(endpoint,params=query).status_code==404
    login('GST')
    assert client.get('/api/analysis-comparisons',params=query).status_code==403
    client.post('/api/auth/logout')
    assert client.get('/api/analysis-comparisons/export',params=query).status_code==401

def test_same_day_and_crs_warnings(client,login):
    query=pair(client,login)
    with SessionLocal() as db:
        job=db.get(AnalysisResult,query['second_id'])
        raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==job.layer_id))
        raster.acquired_at='2026-06-01';raster.crs='EPSG:32642';db.commit()
    result=client.get('/api/analysis-comparisons',params=query).json()
    assert result['days_between']==0
    assert {'same_acquisition_date','different_source_crs'} <= set(result['warnings'])
