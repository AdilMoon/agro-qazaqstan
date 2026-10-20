"""Transactional outbox. Delivery is at-least-once; worker claim is compare-and-swap."""
import logging
from datetime import timedelta
from threading import Event, Thread
from sqlalchemy import select, update, delete
from .db import SessionLocal, now
from .models import JobOutbox, AnalysisResult

log = logging.getLogger(__name__)

def drain_outbox(deliver=None, limit=50):
    if deliver is None:
        from .jobs import dispatch
        deliver = dispatch
    with SessionLocal() as db:
        ids = list(db.scalars(select(JobOutbox.job_id).where(JobOutbox.next_attempt_at <= now()).order_by(JobOutbox.next_attempt_at).limit(limit)))
    delivered = 0
    for job_id in ids:
        with SessionLocal() as db:
            event = db.get(JobOutbox, job_id)
            job = db.get(AnalysisResult, job_id)
            if not event: continue
            if not job or job.status != 'queued':
                db.execute(delete(JobOutbox).where(JobOutbox.job_id == job_id)); db.commit()
                continue
            claimed = db.execute(update(JobOutbox).where(JobOutbox.job_id == job_id, JobOutbox.next_attempt_at <= now()).values(
                next_attempt_at=now()+timedelta(seconds=min(300, 30*2**min(event.attempts, 4))),
                attempts=JobOutbox.attempts+1))
            db.commit()
            if not claimed.rowcount: continue
        try:
            deliver(job_id)
            delivered += 1
        except Exception:
            log.exception('Outbox delivery failed for %s; will retry', job_id)
            with SessionLocal() as db:
                db.execute(update(JobOutbox).where(JobOutbox.job_id == job_id).values(last_error='Broker unavailable; delivery will retry'))
                db.commit()
    return delivered

def start_local_dispatcher():
    stopped = Event()
    def loop():
        while not stopped.wait(10):
            try:
                drain_outbox()
                from .jobs import recover_stale_jobs
                recover_stale_jobs()
            except Exception:
                log.exception('Local outbox scan failed')
    thread = Thread(target=loop, name='agro-outbox', daemon=True)
    thread.start()
    return stopped, thread
