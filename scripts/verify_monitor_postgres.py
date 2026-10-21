"""Run workflow writes in temporary PostgreSQL tables; roll everything back."""
from datetime import date
from fastapi import HTTPException
from sqlalchemy import select, func
from verify_register_postgres import verify
from app.models import User, Membership, AnalysisResult, Anomaly, RasterDataset, Counter, AuditLog
from app.agronomy_models import FieldWork
from app.monitor_models import MonitorCase, MonitorEvent
from app.monitor_cases import Change, Inspection, apply_change, apply_inspection, issues, summary, detail, seasons


def check_monitor(db, user):
    db.get(User,user.id).verified=True
    db.add(Membership(workspace_id='mine',user_id=user.id,role='owner'))
    db.add(AnalysisResult(id='monitor-job',code='MONITOR-TEST',layer_id='mine',owner_id=user.id,
        index_name='NDVI',status='completed',parameters={'low_threshold':.2},statistics={'mean':.1,'demo':True}))
    db.flush()
    db.add(Anomaly(id='monitor-signal',code='SIGNAL-TEST',analysis_id='monitor-job',severity='high',message='Temporary PostgreSQL signal'))
    db.add(RasterDataset(layer_id='mine',path='unused',bands={},bounds=[69,51,70,52],crs='EPSG:4326',acquired_at='2026-10-01'))
    db.flush()
    def page(**overrides):
        return issues(**(dict(status='open',severity=None,mine=False,overdue=False,q='',offset=0,limit=20,user=user,db=db)|overrides))
    assert page()['total']==1 and summary(user,db)['open']==1
    change=Change(expected_revision=0,status='in_progress',assignee_id=user.id,due_date=date(2020,1,1),comment='PostgreSQL assignment check')
    apply_change(db,'monitor-signal',change,user)
    assert page(mine=True,overdue=True)['total']==1
    assert detail('monitor-signal',user,db)['events'][0]['comment']==change.comment
    try: apply_change(db,'monitor-signal',change,user)
    except HTTPException as exc: assert exc.status_code==409
    else: raise AssertionError('Stale revision was accepted')
    candidates=seasons('monitor-signal',2026,user,db)
    assert candidates[0]['id']=='season'
    request=Inspection(expected_revision=1,season_id='season',title='Temporary inspection',planned_date=date(2026,10,22),comment='PostgreSQL atomic inspection')
    work=apply_inspection(db,'monitor-signal',request,user)
    result=detail('monitor-signal',user,db)
    assert result['revision']==2 and result['work']['id']==work.id
    assert result['status']=='in_progress'
    try: apply_inspection(db,'monitor-signal',request,user)
    except HTTPException as exc: assert exc.status_code==409
    else: raise AssertionError('Duplicate inspection was accepted')
    assert db.scalar(select(func.count()).select_from(FieldWork))==1
    assert db.scalar(select(func.count()).select_from(MonitorEvent))==2
    user.workspace_id='other'
    assert page()['total']==0 and summary(user,db)['open']==0
    user.workspace_id='mine'
    return ['monitoring: assignment, UTC deadline, filtered counts, history and stale revision',
            'monitoring: overlapping season selection, atomic linked inspection, duplicate prevention and workspace isolation']


if __name__=='__main__':
    verify(extra_tables=tuple(model.__table__ for model in (Membership, AnalysisResult, Anomaly, RasterDataset,
        FieldWork, MonitorCase, MonitorEvent, Counter, AuditLog)),extra_checks=check_monitor)
