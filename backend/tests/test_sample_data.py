from sqlalchemy import select, func
from app.db import SessionLocal
from app.models import User, Layer, Feature, AnalysisResult, Workspace
from app.agronomy_models import CropSeason, FieldWork
from app.sample_data import YEAR


def counts():
    with SessionLocal() as db:
        return [db.scalar(select(func.count()).select_from(model))
                for model in (Workspace, Layer, Feature, CropSeason, FieldWork, AnalysisResult)]


def test_example_requires_auth_csrf_and_non_guest(client, login):
    assert client.post('/api/workspaces/example').status_code == 401
    login('FRM')
    client.headers.pop('X-CSRF-Token')
    assert client.post('/api/workspaces/example').status_code == 403
    login('GST')
    assert client.post('/api/workspaces/example').status_code == 403


def test_example_is_private_complete_and_idempotent(client, login):
    user=login('FRM')
    original_workspace=user['workspace_id']
    response=client.post('/api/workspaces/example')
    assert response.status_code == 200, response.text
    farm=response.json()
    assert farm['created'] and farm['id']!=original_workspace
    assert client.get('/api/agronomy/fields',params={'year':YEAR}).json()['total']==0
    client.headers['X-Workspace-ID']=farm['id']
    fields=client.get('/api/agronomy/fields',params={'year':YEAR}).json()
    assert fields['total']==12 and all(f['demo'] and f['can_edit'] for f in fields['items'])
    summary=client.get('/api/agronomy/summary',params={'year':YEAR}).json()
    assert summary['seasons']==12 and float(summary['harvest_t'])>0
    assert client.get('/api/field-work').json()['total']==96
    with SessionLocal() as db:
        layer=db.scalar(select(Layer).where(Layer.workspace_id==farm['id']))
        assert layer.access=='INT' and layer.demo
        layer.name='My edited example'
        db.commit()
    before=counts()
    repeated=client.post('/api/workspaces/example').json()
    assert repeated['id']==farm['id'] and not repeated['created']
    assert counts()==before
    with SessionLocal() as db:
        assert db.scalar(select(Layer).where(Layer.name=='My edited example')) is not None
        seasons=list(db.scalars(select(CropSeason)))
        assert len(seasons)==24 and all(s.area_ha>0 for s in seasons)
        assert all(s.harvest_date is not None for s in seasons if s.harvest_t is not None)


def test_different_users_never_share_example_membership_or_fields(client, login):
    login('FRM'); first=client.post('/api/workspaces/example').json()['id']
    login('ANL'); second=client.post('/api/workspaces/example').json()['id']
    assert first!=second
    client.headers['X-Workspace-ID']=first
    assert client.get('/api/agronomy/fields',params={'year':YEAR}).status_code==404
    client.headers['X-Workspace-ID']=second
    assert client.get('/api/agronomy/fields',params={'year':YEAR}).json()['total']==12


def test_public_catalog_has_labelled_computed_outputs_without_demo_accounts(client, login):
    from app.publish_showcase import publish
    with SessionLocal() as db:
        original_users=db.scalar(select(func.count()).select_from(User))
    result=publish('adm@example.com')
    assert result['public_fields']==60 and result['analyses']==9
    dashboard=client.get('/api/dashboard').json()
    assert dashboard['has_demo'] and not dashboard['demo']
    assert dashboard['features']==60 and len(dashboard['regions'])==5
    assert len([s for s in dashboard['series'] if s['index']=='NDVI'])==6
    assert dashboard['ndvi'] is not None
    layers=client.get('/api/layers').json()['items']
    assert len(layers)==11 and all(l['demo'] and l['name'].startswith('DEMO') for l in layers)
    jobs=client.get('/api/analyses').json()
    assert len(jobs)==9 and all(j['status']=='completed' and j['statistics']['demo'] for j in jobs)
    download=client.get('/api/analyses/'+jobs[0]['id']+'/download')
    assert download.status_code==200 and download.content[:2] in (b'II',b'MM')
    preview=client.get('/api/analyses/'+jobs[0]['id']+'/preview.png')
    assert preview.status_code==200 and preview.content.startswith(b'\x89PNG')
    before=counts()
    publish('adm@example.com')
    assert counts()==before
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(User))==original_users
    login('ANL')
    assert client.delete('/api/layers/'+layers[0]['id']).status_code==403
    assert client.get('/api/agronomy/fields',params={'year':YEAR}).json()['total']==0
