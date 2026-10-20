from test_agronomy import field, season
from test_api import create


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
