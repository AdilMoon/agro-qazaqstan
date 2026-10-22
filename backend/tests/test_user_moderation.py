from datetime import timedelta, date
from sqlalchemy import select, func, text
from app.db import SessionLocal, now, engine
from app.models import User, Session, Verification, PasswordReset, Workspace, Membership, Layer, Feature, AnalysisResult, Anomaly, AuditLog
from app.agronomy_models import CropSeason, FieldWork
from app.monitor_models import MonitorCase
from app.auth import digest, hash_password
from app.migrate import migrate


def remove(client, user, **changes):
    return client.request('DELETE','/api/users/'+user['id'],json={'confirmation_code':user['code'],'reason':'abusive_profile',**changes})


def test_delete_requires_admin_csrf_confirmation_and_protects_admins(client, login):
    with SessionLocal() as db:
        target=db.scalar(select(User).where(User.role=='FRM'))
        farmer={'id':target.id,'code':target.code}
    assert remove(client,farmer).status_code==401
    login('ANL'); assert remove(client,farmer).status_code==403
    admin=login('ADM')
    assert remove(client,admin).status_code==400
    assert remove(client,farmer,confirmation_code='wrong').status_code==409
    assert remove(client,farmer,reason='invalid').status_code==422
    with SessionLocal() as db:
        other=db.scalar(select(User).where(User.role=='ANL')); other.role='ADM'
        db.commit(); other_admin={'id':other.id,'code':other.code}
    assert remove(client,other_admin).status_code==409
    client.headers.pop('X-CSRF-Token')
    assert remove(client,farmer).status_code==403


def test_removal_revokes_identity_and_tokens_but_preserves_shared_data(client,login,polygon):
    farmer=login('FRM'); cookie=client.cookies.get('agro_session')
    layer=client.post('/api/layers',json={'name':'Shared business record','geojson':polygon,'access':'INT'}).json()
    with SessionLocal() as db:
        colleague=db.scalar(select(User).where(User.role=='ANL'))
        shared=Workspace(name='Working team',owner_id=farmer['id'])
        db.add(shared); db.flush()
        db.add_all([Membership(workspace_id=shared.id,user_id=farmer['id'],role='owner'),
                    Membership(workspace_id=shared.id,user_id=colleague.id,role='editor')])
        db.add(Verification(token_hash=digest('verify-test-token-12345678'),user_id=farmer['id'],expires_at=now()+timedelta(days=1)))
        db.add(PasswordReset(token_hash=digest('reset-test-token-123456789'),user_id=farmer['id'],expires_at=now()+timedelta(minutes=15)))
        job=AnalysisResult(code='ANL-DELETE-TEST',layer_id=layer['id'],owner_id=farmer['id'],index_name='NDVI',status='queued')
        db.add(job); db.flush()
        feature=db.scalar(select(Feature).where(Feature.layer_id==layer['id']))
        season=CropSeason(code='SEA-DELETE-TEST',feature_id=feature.id,year=2026,crop='wheat',area_ha=1,status='active',created_by=farmer['id'])
        db.add(season); db.flush()
        work=FieldWork(code='WRK-DELETE-TEST',season_id=season.id,kind='scouting',title='Keep shared work',planned_date=date(2026,10,22),assignee_id=farmer['id'],created_by=farmer['id'])
        anomaly=Anomaly(code='ANO-DELETE-TEST',analysis_id=job.id,severity='medium',message='Keep historical signal')
        db.add_all([work,anomaly]); db.flush()
        db.add(MonitorCase(anomaly_id=anomaly.id,assignee_id=farmer['id'],revision=3))
        db.commit(); shared_id=shared.id; colleague_id=colleague.id; job_id=job.id; work_id=work.id; anomaly_id=anomaly.id
    admin=login('ADM')
    response=remove(client,farmer)
    assert response.status_code==200,response.text
    assert all(u['id']!=farmer['id'] for u in client.get('/api/users').json())
    assert client.get('/api/users',params={'q':'frm@example.com'}).json()==[]
    assert client.get('/api/auth/me',headers={'Cookie':'agro_session='+cookie}).json()['user'] is None
    assert client.get('/api/layers/'+layer['id']).status_code==200
    assert client.patch('/api/users/'+farmer['id'],json={'role':'FRM','active':True}).status_code==404
    assert remove(client,farmer).status_code==200
    with SessionLocal() as db:
        target=db.get(User,farmer['id'])
        assert target.deleted_at and not target.active and not target.verified
        assert target.name!='FRM' and target.email!='frm@example.com' and target.password_hash=='!deleted'
        for model in (Session,Verification,PasswordReset,Membership):
            assert db.scalar(select(func.count()).select_from(model).where(model.user_id==target.id))==0
        assert db.get(Membership,(shared_id,colleague_id)).role=='editor'
        assert db.get(Membership,(shared_id,admin['id'])).role=='owner'
        assert db.get(Workspace,farmer['workspace_id']).name=='Archive · '+farmer['code']
        assert db.get(AnalysisResult,job_id).status=='cancelled'
        assert db.get(FieldWork,work_id).assignee_id is None and db.get(FieldWork,work_id).revision==2
        assert db.get(MonitorCase,anomaly_id).assignee_id is None and db.get(MonitorCase,anomaly_id).revision==4
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action=='user.deleted'))==1
    assert client.post('/api/auth/login',json={'email':'frm@example.com','password':'TestingPassword123!'}).status_code==401
    assert client.post('/api/auth/verify',json={'token':'verify-test-token-12345678'}).status_code==400
    assert client.post('/api/auth/reset-password',json={'token':'reset-test-token-123456789','password':'SomePassword123!'}).status_code==400
    migrate()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Membership).where(Membership.user_id==farmer['id']))==0


def test_search_is_paginated_and_treats_wildcards_literally(client,login):
    login('ADM')
    first=client.get('/api/users',params={'limit':1}).json()
    second=client.get('/api/users',params={'limit':1,'offset':1}).json()
    assert len(first)==len(second)==1 and first[0]['id']!=second[0]['id']
    assert len(client.get('/api/users',params={'q':'FRM@EXAMPLE.COM'}).json())==1
    assert client.get('/api/users',params={'q':'%'}).json()==[]


def test_migration_adds_deletion_marker_without_changing_existing_access(client,login):
    farmer=login('FRM')
    with engine.begin() as connection:
        connection.execute(text('ALTER TABLE users DROP COLUMN deleted_at'))
    migrate(); migrate()
    with SessionLocal() as db:
        user=db.get(User,farmer['id'])
        assert user.deleted_at is None and user.active and user.verified
    assert client.get('/api/auth/me').json()['user']['id']==farmer['id']
