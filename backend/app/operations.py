"""Health probes and restricted operational diagnostics."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select, func, text
from . import config
from .db import get_db, engine, now
from .auth import roles
from .models import AnalysisResult, JobOutbox
router=APIRouter(prefix='/api',tags=['Operations'])

@router.get('/health/live')
def live():
    return {'status':'ok'}

@router.get('/health/ready')
def ready(db=Depends(get_db)):
    checks={}
    try:
        db.execute(text('SELECT 1'))
        if engine.dialect.name=='postgresql': db.execute(text('SELECT PostGIS_Version()'))
        checks['database']='ok'
    except Exception:
        checks['database']='unavailable'
    if config.REDIS_URL:
        try:
            import redis
            client=redis.Redis.from_url(config.REDIS_URL,socket_timeout=2,socket_connect_timeout=2)
            try: client.ping()
            finally: client.close()
            checks['broker']='ok'
        except Exception:
            checks['broker']='unavailable'
    else: checks['broker']='request-scoped' if config.SERVERLESS else 'local'
    healthy='unavailable' not in checks.values()
    return JSONResponse({'status':'ready' if healthy else 'not_ready','checks':checks},status_code=200 if healthy else 503)

@router.get('/operations/queue')
def queue_status(user=Depends(roles('ADM')),db=Depends(get_db)):
    counts=dict(db.execute(select(AnalysisResult.status,func.count()).group_by(AnalysisResult.status)).all())
    oldest=db.scalar(select(func.min(AnalysisResult.created_at)).where(AnalysisResult.status=='queued'))
    pending=db.scalar(select(func.count()).select_from(JobOutbox))
    failures=db.scalar(select(func.count()).select_from(JobOutbox).where(JobOutbox.last_error.is_not(None)))
    return {'jobs_by_status':counts,'outbox_pending':pending,'outbox_delivery_failures':failures,
        'oldest_queued_seconds':max(0,int((now()-oldest).total_seconds())) if oldest else 0}
