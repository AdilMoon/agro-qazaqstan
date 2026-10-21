from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import date
from sqlalchemy import select, func
from app.db import SessionLocal
from app.models import AnalysisResult, Anomaly, RasterDataset, Membership, User
from app.monitor_models import MonitorCase, MonitorEvent
from app.agronomy_models import FieldWork
from test_agronomy import field, season


def signal(client, login, polygon):
    user=login()
    layer, fid=field(client, polygon)
    s=season(client,fid,year=2026)
    with SessionLocal() as db:
        job=AnalysisResult(id='signal-job',code='JOB-SIGNAL',layer_id=layer['id'],owner_id=user['id'],
            index_name='NDVI',status='completed',parameters={'low_threshold':.2},statistics={'mean':.12,'low_percent':60,'demo':True})
        db.add(job);db.flush()
        db.add(Anomaly(id='signal',code='ANO-SIGNAL',analysis_id=job.id,severity='high',message='Test signal'))
        db.add(RasterDataset(layer_id=layer['id'],path='unused',bands={},bounds=[69,51,70,52],crs='EPSG:4326',acquired_at='2026-10-01'))
        db.commit()
    return user,layer,fid,s


def payload(revision=0,**kwargs):
    return dict(expected_revision=revision,status='in_progress',assignee_id=None,due_date=None,comment='Reviewing source data',**kwargs)


def test_monitor_workflow_conflicts_history_and_filters(client,login,polygon):
    user,layer,fid,s=signal(client,login,polygon)
    assert client.get('/api/monitoring/issues').json()['total']==1
    body=payload();body.update(assignee_id=user['id'],due_date='2026-01-01')
    changed=client.patch('/api/monitoring/issues/signal',json=body)
    assert changed.status_code==200,changed.text
    assert changed.json()['revision']==1 and changed.json()['overdue'] is True
    assert changed.json()['events'][0]['actor']==user['name']
    assert client.patch('/api/monitoring/issues/signal',json=body).status_code==409
    assert client.get('/api/monitoring/issues?mine=true&overdue=true&severity=high&q=ANO').json()['total']==1
    assert client.get('/api/monitoring/issues?q=%25').json()['total']==0
    summary=client.get('/api/monitoring/summary').json()
    assert summary['open']==summary['mine']==summary['overdue']==1 and summary['latest_acquired_at']=='2026-10-01'
    body.update(expected_revision=1,status='dismissed',comment='Confirmed synthetic data')
    assert client.patch('/api/monitoring/issues/signal',json=body).json()['status']=='dismissed'
    assert client.get('/api/monitoring/issues').json()['total']==0
    assert client.get('/api/monitoring/issues?status=dismissed').json()['total']==1
    body.update(expected_revision=2,status='new')
    assert client.patch('/api/monitoring/issues/signal',json=body).json()['revision']==3
    assert len(client.get('/api/monitoring/issues/signal').json()['events'])==3


def test_monitor_privacy_roles_and_validation(client,login,polygon):
    user,layer,fid,s=signal(client,login,polygon)
    for query in ['status=bad','severity=urgent','limit=101','offset=-1']:
        assert client.get('/api/monitoring/issues?'+query).status_code==422
    body=payload();body['assignee_id']='not-a-member'
    assert client.patch('/api/monitoring/issues/signal',json=body).status_code==422
    body=payload();body['comment']=' '
    assert client.patch('/api/monitoring/issues/signal',json=body).status_code==422
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(MonitorCase))==0
        # A viewer can read signals but cannot mutate them or be assigned.
        db.get(Membership,(user['workspace_id'],user['id'])).role='viewer';db.commit()
    assert client.get('/api/monitoring/issues/signal').status_code==200
    assert client.patch('/api/monitoring/issues/signal',json=payload()).status_code==403
    login('FRM')
    assert client.get('/api/monitoring/issues').json()['total']==0
    assert client.get('/api/monitoring/issues/signal').status_code==404
    login('GST')
    assert client.get('/api/monitoring/issues').status_code==403
    client.cookies.clear()
    assert client.get('/api/monitoring/issues').status_code==401


def test_inspection_creation_is_atomic_and_closing_requires_completion(client,login,polygon):
    user,layer,fid,s=signal(client,login,polygon)
    assert client.get('/api/monitoring/issues/signal/seasons?year=2026').json()[0]['id']==s['id']
    body=dict(expected_revision=0,season_id=s['id'],title='Inspect vegetation',planned_date='2030-01-01',comment='Inspect source signal')
    assert client.post('/api/monitoring/issues/signal/inspection',json=body).status_code==422
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(FieldWork))==0
        assert db.scalar(select(func.count()).select_from(MonitorCase))==0
    body['planned_date']='2026-10-22'
    created=client.post('/api/monitoring/issues/signal/inspection',json=body)
    assert created.status_code==201,created.text
    record=created.json()
    assert record['status']=='in_progress' and record['has_inspection']
    assert record['work']['title']=='Inspect vegetation'
    assert client.post('/api/monitoring/issues/signal/inspection',json=body).status_code==409
    close=payload(1);close['status']='resolved'
    assert client.patch('/api/monitoring/issues/signal',json=close).status_code==409
    work_id=record['work']['id']
    assert client.post('/api/field-work/'+work_id+'/status',json={'status':'cancelled','expected_revision':1}).status_code==200
    assert client.patch('/api/monitoring/issues/signal',json=close).json()['status']=='resolved'
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(FieldWork))==1
        assert db.scalar(select(func.count()).select_from(MonitorEvent))==2


def test_concurrent_initial_triage_has_one_winner(client,login,polygon):
    user,layer,fid,s=signal(client,login,polygon)
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.monitor_cases import Change,apply_change
    actor=SimpleNamespace(**user)
    barrier=Barrier(2)
    def worker():
        with SessionLocal() as db:
            barrier.wait()
            try:
                apply_change(db,'signal',Change(**payload()),actor);db.commit();return 200
            except HTTPException as exc:
                db.rollback();return exc.status_code
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _:worker(),range(2)))==[200,409]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(MonitorEvent))==1


def test_inspection_overlap_and_linked_field_acl(client,login,polygon):
    user,layer,fid,s=signal(client,login,polygon)
    from app.models import Layer
    other_layer,other_fid=field(client,polygon)
    other_season=season(client,other_fid,year=2026)
    body=dict(expected_revision=0,season_id=other_season['id'],title='DEMO field inspection',
              planned_date='2026-10-22',comment='Check field overlap and visibility')
    with SessionLocal() as db:
        raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer['id']))
        raster.bounds=[10,10,11,11];db.commit()
    assert client.get('/api/monitoring/issues/signal/seasons?year=2026').json()==[]
    assert client.post('/api/monitoring/issues/signal/inspection',json=body).status_code==422
    with SessionLocal() as db:
        db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer['id'])).bounds=[69,51,70,52];db.commit()
    assert client.post('/api/monitoring/issues/signal/inspection',json=body).status_code==201
    with SessionLocal() as db:
        db.get(Layer,other_layer['id']).access='CONF';db.commit()
    detail=client.get('/api/monitoring/issues/signal').json()
    assert detail['has_inspection'] and detail['work'] is None and 'work_id' not in detail
    assert 'DEMO field inspection' not in str(detail['events'])
