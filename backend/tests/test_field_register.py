from test_agronomy import field, season
from test_api import create
import csv
import io
from copy import deepcopy
import pytest
from app.db import SessionLocal
from app.models import Layer


def named_field(client, polygon, name, region='North'):
    shape = deepcopy(polygon)
    shape['features'][0]['properties']['name'] = name
    layer, fid = field(client, shape)
    with SessionLocal() as db:
        db.get(Layer, layer['id']).region = region
        db.commit()
    return fid


def csv_rows(response):
    assert response.status_code == 200, response.text
    return list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))


def test_register_year_search_pagination_geometry(client,login,polygon):
    login()
    _,fid=field(client,polygon)
    s=season(client,fid)
    page=client.get('/api/agronomy/fields?year=2025&limit=1').json()
    assert page['total']==1 and page['limit']==1
    row=page['items'][0]
    assert row['id']==fid and row['name']=='Field'
    assert row['season']['id']==s['id'] and row['can_edit']
    assert row['geometry']['type']=='Polygon'
    assert client.get('/api/agronomy/fields?year=2026').json()['items'][0]['season'] is None
    assert client.get('/api/agronomy/fields?year=2025&q=field').json()['total']==1
    assert client.get('/api/agronomy/fields?year=2025&q=missing').json()['total']==0
    assert client.get('/api/agronomy/fields?year=2025&offset=1').json()['items']==[]
    assert client.get('/api/agronomy/fields?year=1900').status_code==422
    assert client.get('/api/agronomy/fields?year=2025&limit=101').status_code==422


def test_register_does_not_leak_public_layer_seasons(client,login,polygon):
    login('ANL');_,fid=field(client,polygon,'PUB');season(client,fid)
    login('FRM')
    assert client.get('/api/agronomy/fields?year=2025').json()['total']==0
    login('GST')
    assert client.get('/api/agronomy/fields?year=2025').status_code==403


def test_register_workspace_viewer_cannot_edit(client,login,polygon):
    login('ANL')
    workspace=client.post('/api/workspaces',json={'name':'Register test'}).json()
    wid=workspace['id']
    client.headers['X-Workspace-ID']=wid
    layer,fid=field(client,polygon)
    season(client,fid)
    assert client.post('/api/workspaces/'+wid+'/members',json={'email':'frm@example.com','role':'viewer'}).status_code==201
    del client.headers['X-Workspace-ID']
    login('FRM')
    client.headers['X-Workspace-ID']=wid
    row=client.get('/api/agronomy/fields?year=2025').json()['items'][0]
    assert row['id']==fid and not row['can_edit']
    assert client.post('/api/fields/'+fid+'/seasons',json={'year':2026,'crop':'wheat','area_ha':10}).status_code==403
    del client.headers['X-Workspace-ID']


def test_register_excludes_nonpolygon_features(client,login,polygon):
    login()
    create(client,{'type':'Feature','geometry':{'type':'Point','coordinates':[69,51]},'properties':{}},'INT')
    field(client,polygon)
    page=client.get('/api/agronomy/fields?year=2025').json()
    assert page['total']==1
    assert all(row['geometry']['type']=='Polygon' for row in page['items'])


def test_combined_filters_totals_and_regions_are_before_pagination(client,login,polygon):
    login()
    alpha = named_field(client, polygon, 'Alpha')
    beta = named_field(client, polygon, 'Beta')
    gamma = named_field(client, polygon, 'Gamma', 'South')
    season(client, alpha)
    season(client, beta, crop='barley')
    season(client, gamma, year=2024)
    all_fields = client.get('/api/agronomy/fields?year=2025&limit=1').json()
    assert all_fields['total'] == 3
    assert len(all_fields['items']) == 1
    assert all_fields['counts'] == dict(planned=2, active=0, harvested=0, closed=0, no_season=1)
    assert all_fields['area_ha'] == pytest.approx(all_fields['items'][0]['area_ha'] * 3, abs=.001)
    assert all_fields['regions'] == ['North', 'South']
    narrowed = client.get('/api/agronomy/fields?year=2025&region=North&crop=wheat&status=planned').json()
    assert [r['id'] for r in narrowed['items']] == [alpha]
    assert narrowed['total'] == 1 and narrowed['counts']['no_season'] == 0
    assert narrowed['regions'] == ['North', 'South']
    assert client.get('/api/agronomy/fields?year=2025&status=no_season').json()['items'][0]['id'] == gamma
    empty = client.get('/api/agronomy/fields?year=2025&status=no_season&crop=wheat').json()
    assert empty['total'] == empty['area_ha'] == sum(empty['counts'].values()) == 0


@pytest.mark.parametrize('query', ['%', '_', '\\'])
def test_search_wildcards_are_literal(client,login,polygon,query):
    login()
    fid = named_field(client, polygon, 'Literal ' + query)
    named_field(client, polygon, 'Ordinary')
    params = {'year':2025, 'q':query}
    assert [r['id'] for r in client.get('/api/agronomy/fields',params=params).json()['items']] == [fid]
    assert [r['field_id'] for r in csv_rows(client.get('/api/agronomy/fields/export',params=params))] == [fid]


def test_sorting_and_export_use_identical_order_and_all_pages(client,login,polygon):
    login()
    small = deepcopy(polygon)
    small['features'][0]['geometry']['coordinates'] = [[[69,51],[69.005,51],[69.005,51.005],[69,51.005],[69,51]]]
    alpha = named_field(client, polygon, 'Alpha')
    beta = named_field(client, small, 'Beta')
    for sort, expected in [('name',[alpha,beta]),('area_desc',[alpha,beta]),('area_asc',[beta,alpha])]:
        pages = [client.get('/api/agronomy/fields',params={'year':2025,'sort':sort,'limit':1,'offset':i}).json() for i in (0,1)]
        assert [p['items'][0]['id'] for p in pages] == expected
        assert pages[0]['area_ha'] == pages[1]['area_ha']
        rows = csv_rows(client.get('/api/agronomy/fields/export',params={'year':2025,'sort':sort}))
        assert [r['field_id'] for r in rows] == expected
        assert all(r['season_status'] == 'no_season' for r in rows)
    assert client.get('/api/agronomy/fields?year=2025&sort=name').json()['items'][0]['id'] == alpha


def test_export_escaping_and_limit(client,login,polygon,monkeypatch):
    from app import field_register
    login()
    fid = named_field(client,polygon,' =1+1','@region')
    season(client,fid)
    response = client.get('/api/agronomy/fields/export?year=2025&crop=wheat')
    rows = csv_rows(response)
    assert rows[0]['field_name'] == "' =1+1"
    assert rows[0]['region'] == "'@region"
    assert rows[0]['crop'] == 'wheat' and rows[0]['season_area_ha'] == '50.000'
    assert 'no-store' in response.headers['cache-control']
    assert 'agro-fields-2025.csv' in response.headers['content-disposition']
    monkeypatch.setattr(field_register,'EXPORT_LIMIT',0)
    assert client.get('/api/agronomy/fields/export?year=2025').status_code == 413


def test_export_and_region_options_do_not_cross_workspaces(client,login,polygon):
    login('ANL')
    shape = deepcopy(polygon)
    shape['features'][0]['properties']['name'] = 'Private farm data'
    layer, fid = field(client,shape,'PUB')
    season(client,fid)
    with SessionLocal() as db:
        db.get(Layer,layer['id']).region = 'Hidden region'
        db.commit()
    login('FRM')
    page = client.get('/api/agronomy/fields?year=2025').json()
    assert page['regions'] == [] and page['area_ha'] == 0
    assert sum(page['counts'].values()) == 0
    assert csv_rows(client.get('/api/agronomy/fields/export?year=2025')) == []
    login('GST')
    assert client.get('/api/agronomy/fields/export?year=2025').status_code == 403


@pytest.mark.parametrize('param,value',[('status','cancelled'),('crop','invalid'),('sort','SQL'),('year','1900')])
def test_register_and_export_validate_filters(client,login,param,value):
    login()
    for path in ['/fields','/fields/export']:
        assert client.get('/api/agronomy'+path,params={'year':2025,param:value}).status_code == 422
