"""Native PostgreSQL writes and conflicts, entirely inside rolled-back temp tables."""
from datetime import date
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import select, func
from verify_register_postgres import verify
from app.agronomy_models import FieldWork, CropSeason
from app.models import AuditLog
from app.work_planning import apply_reschedule, RescheduleInput


def check_planning(db,user):
    db.add(CropSeason(id='foreign-season',code='FOREIGN',feature_id='hidden',year=2026,
        crop='wheat',area_ha=10,created_by=user.id))
    db.flush()
    for wid, sid, day in [('work-a','season',date(2026,5,30)),('work-b','season',date(2026,6,1)),
        ('work-hidden','foreign-season',date(2026,6,1))]:
        db.add(FieldWork(id=wid,code=wid,season_id=sid,created_by=user.id,
            kind='scouting',title=wid,planned_date=day))
    db.flush()
    def payload(ids=('work-a','work-b'),revision=1,days=7):
        return RescheduleInput(items=[{'id':wid,'expected_revision':revision} for wid in ids],
            days=days,reason='Temporary PostgreSQL verification')
    result=apply_reschedule(db,user,payload())
    assert result.count==2
    assert [item.planned_date for item in result.items]==[date(2026,6,6),date(2026,6,8)]
    assert all(item.revision==2 for item in result.items)
    assert db.scalar(select(func.count()).select_from(AuditLog))==2
    def rejected(actor,body,expected_status):
        before=[(row.id,row.planned_date,row.revision) for row in db.scalars(select(FieldWork).order_by(FieldWork.id))]
        try:
            apply_reschedule(db,actor,body)
            raise AssertionError('Expected request to fail')
        except HTTPException as exc:
            assert exc.status_code==expected_status
        after=[(row.id,row.planned_date,row.revision) for row in db.scalars(select(FieldWork).order_by(FieldWork.id))]
        assert before==after
        assert db.scalar(select(func.count()).select_from(AuditLog))==2
    rejected(user,payload(),409)
    rejected(user,payload(('work-a','work-hidden'),revision=2),404)
    viewer=SimpleNamespace(id='viewer',workspace_id='mine',workspace_role='viewer',role='FRM')
    rejected(viewer,payload(revision=2),403)
    db.get(FieldWork,'work-b').planned_date=date(2027,12,30);db.flush()
    rejected(user,payload(revision=2),422)
    db.get(FieldWork,'work-b').planned_date=date(2026,6,8)
    db.get(FieldWork,'work-b').status='in_progress';db.flush()
    rejected(user,payload(revision=2),409)
    db.get(FieldWork,'work-b').status='planned'
    db.get(CropSeason,'season').status='closed';db.flush()
    rejected(user,payload(revision=2),409)
    return ['atomic PostgreSQL work updates, revisions and audit',
        'stale retry and mixed-workspace batch rejected without partial updates',
        'viewer, season-window, work-status and closed-season validation']


if __name__=='__main__':
    verify(extra_tables=(FieldWork.__table__,AuditLog.__table__),extra_checks=check_planning)
