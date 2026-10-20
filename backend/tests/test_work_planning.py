import pytest
from sqlalchemy import select, func
from app.db import SessionLocal
from app.models import AuditLog
from app.agronomy_models import CropSeason
from test_agronomy import field, season, work, transition

ENDPOINT = '/api/agronomy/work/reschedule'


def body(*rows, days=7):
    return {'items':[{'id':r['id'],'expected_revision':r['revision']} for r in rows],
        'days':days,'reason':'Weather forecast changed'}


def test_reschedule_multiple_seasons_calendar_and_activity(client,login,polygon):
    login()
    _, fid1 = field(client,polygon)
    _, fid2 = field(client,polygon)
    s1, s2 = season(client,fid1), season(client,fid2)
    a = work(client,s1['id'],planned_date='2025-05-30')
    b = work(client,s2['id'],planned_date='2025-06-01')
    response = client.post(ENDPOINT,json=body(b,a))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['count'] == 2
    assert [r['id'] for r in result['items']] == [b['id'],a['id']]
    assert [r['planned_date'] for r in result['items']] == ['2025-06-08','2025-06-06']
    assert all(r['revision']==2 for r in result['items'])
    assert client.get('/api/agronomy/calendar?year=2025&month=5').json()['total']==0
    assert client.get('/api/agronomy/calendar?year=2025&month=6').json()['total']==2
    event = client.get(f'/api/fields/{fid1}/activity?kind=work').json()['items'][0]
    assert event['changed_fields']==['planned_date'] and event['action']=='work.updated'
    with SessionLocal() as db:
        logs=list(db.scalars(select(AuditLog).where(AuditLog.action=='work.updated')))
        assert len(logs)==2
        assert all(log.details['batch_id']==result['batch_id'] for log in logs)
        assert logs[0].details['reason']=='Weather forecast changed'


@pytest.mark.parametrize('invalid',['stale','in_progress','outside_window','closed','missing'])
def test_invalid_item_rolls_back_whole_batch(client,login,polygon,invalid):
    login()
    _, fid=field(client,polygon); s=season(client,fid)
    a=work(client,s['id'])
    b=work(client,s['id'],planned_date='2026-12-29' if invalid=='outside_window' else '2025-05-03')
    if invalid=='stale':
        b['revision']=99
    if invalid=='in_progress':
        b=transition(client,'field-work',b,'in_progress')
    if invalid=='closed':
        with SessionLocal() as db:
            db.get(CropSeason,s['id']).status='closed';db.commit()
    if invalid=='missing':
        b['id']='missing'
    response=client.post(ENDPOINT,json=body(a,b))
    assert response.status_code==({'outside_window':422,'missing':404}.get(invalid,409)),response.text
    unchanged=client.get('/api/field-work/'+a['id']).json()
    assert unchanged['planned_date']==a['planned_date'] and unchanged['revision']==1
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action=='work.updated'))==0


def test_cross_workspace_and_viewer_cannot_reschedule(client,login,polygon):
    login()
    wid=client.post('/api/workspaces',json={'name':'Planning test'}).json()['id']
    client.headers['X-Workspace-ID']=wid
    _,fid=field(client,polygon,'PUB');s=season(client,fid);a=work(client,s['id'])
    assert client.post(f'/api/workspaces/{wid}/members',json={'email':'frm@example.com','role':'viewer'}).status_code==201
    del client.headers['X-Workspace-ID'];login('FRM')
    assert client.post(ENDPOINT,json=body(a)).status_code==404
    client.headers['X-Workspace-ID']=wid
    assert client.post(ENDPOINT,json=body(a)).status_code==403
    del client.headers['X-Workspace-ID'];login('GST')
    assert client.post(ENDPOINT,json=body(a)).status_code==403


def test_retry_cannot_apply_offset_twice_and_backward_cross_year(client,login,polygon):
    login();_,fid=field(client,polygon);s=season(client,fid);a=work(client,s['id'],planned_date='2025-01-02')
    payload=body(a,days=-3)
    first=client.post(ENDPOINT,json=payload)
    assert first.status_code==200 and first.json()['items'][0]['planned_date']=='2024-12-30'
    assert client.post(ENDPOINT,json=payload).status_code==409
    assert client.get('/api/field-work/'+a['id']).json()['planned_date']=='2024-12-30'
    csrf=client.headers.pop('X-CSRF-Token')
    assert client.post(ENDPOINT,json=payload).status_code==403
    client.headers['X-CSRF-Token']=csrf


def test_request_validation(client,login):
    login()
    item={'id':'test','expected_revision':1}
    for changes in [
        {'items':[]},{'items':[item]*2},{'items':[{'id':str(i),'expected_revision':1} for i in range(101)]},
        {'days':0},{'days':366},{'days':-366},{'days':1.5},{'reason':' '},
    ]:
        response=client.post(ENDPOINT,json={'items':[item],'days':7,'reason':'Planning',**changes})
        assert response.status_code==422,response.text


def test_concurrent_opposite_order_batches_only_apply_once(client,login,polygon):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    from app.models import User
    from app.tenancy import set_context
    from app.work_planning import RescheduleInput, reschedule
    user=login()
    _,fid1=field(client,polygon);_,fid2=field(client,polygon)
    a=work(client,season(client,fid1)['id'])
    b=work(client,season(client,fid2)['id'])
    barrier=Barrier(2)
    def request(reverse):
        with SessionLocal() as db:
            actor=db.get(User,user['id']);set_context(db,actor)
            barrier.wait(timeout=10)
            try:
                reschedule(RescheduleInput(**body(*( [b,a] if reverse else [a,b]))),actor,db)
                return 200
            except HTTPException as exc:
                db.rollback();return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes=list(executor.map(request,[False,True]))
    assert sorted(outcomes)==[200,409]
    for row in [a,b]:
        current=client.get('/api/field-work/'+row['id']).json()
        assert current['planned_date']=='2025-05-08' and current['revision']==2
