import hashlib
import secrets
import time
import smtplib
import os
import threading
from collections import defaultdict, deque
from datetime import timedelta
from email.message import EmailMessage
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, delete
from sqlalchemy.orm import Session as DBSession
import bcrypt
from .config import PRODUCTION, ORIGIN, DATA, REDIS_URL
from .db import get_db, now
from .models import User, Session

def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def hash_password(value): return bcrypt.hashpw(value.encode(), bcrypt.gensalt(rounds=12)).decode()
def check_password(value, hashed):
    try: return bcrypt.checkpw(value.encode(), hashed.encode())
    except ValueError: return False

_buckets = defaultdict(deque)
_lock = threading.Lock()
_redis = None
def rate_limit(key, limit=10, window=60):
    global _redis
    from .config import SERVERLESS
    if SERVERLESS:
        from .cloud_limits import database_rate_limit
        return database_rate_limit(key, limit, window)
    if REDIS_URL:
        import redis
        if _redis is None: _redis = redis.Redis.from_url(REDIS_URL, socket_timeout=3)
        script = "local c=redis.call('INCR',KEYS[1]); if c==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return c"
        try: count = _redis.eval(script, 1, f'rate:{key}', window)
        except redis.RedisError: raise HTTPException(503, 'Rate limiter unavailable')
        if count > limit: raise HTTPException(429, 'Too many requests; try again later', headers={'Retry-After':str(window)})
    else:
        with _lock:
            current = time.monotonic()
            if len(_buckets) > 5000:
                for stale in list(_buckets):
                    if not _buckets[stale] or _buckets[stale][-1] < current-window: _buckets.pop(stale, None)
            q = _buckets[key]
            while q and q[0] <= current-window: q.popleft()
            if len(q) >= limit: raise HTTPException(429, 'Too many requests; try again later', headers={'Retry-After':str(window)})
            q.append(current)

def registration_policy():
    from . import config
    enabled = config.REGISTRATION_MODE == 'open' or (config.REGISTRATION_MODE == 'email' and (not config.PRODUCTION or bool(os.getenv('SMTP_HOST'))))
    return {'registration': enabled, 'registration_mode': config.REGISTRATION_MODE}


def can_sign_in(user):
    # Email ownership and permission to use one's own account are separate.
    return user.deleted_at is None and user.active and (user.verified or not user.email_verification_required)


def optional_user(request: Request, db: DBSession = Depends(get_db)):
    token = request.cookies.get('agro_session')
    if not token: return None
    session = db.get(Session, digest(token))
    if not session or session.expires_at < now(): return None
    user = db.get(User, session.user_id)
    if not user or not can_sign_in(user): return None
    from .tenancy import set_context
    set_context(db, user, request.headers.get('X-Workspace-ID'))
    request.state.session = session
    if request.method not in ('GET','HEAD','OPTIONS'):
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''), session.csrf):
            raise HTTPException(403, 'Invalid CSRF token')
    return user

def current_user(user=Depends(optional_user)):
    if not user: raise HTTPException(401, 'Sign in required')
    return user

def roles(*allowed):
    def dependency(user=Depends(current_user)):
        if user.role not in allowed: raise HTTPException(403, 'Insufficient permissions')
        return user
    return dependency

def create_session(db, user, response):
    from .tenancy import ensure_personal, set_context
    ensure_personal(db, user)
    set_context(db, user)
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(32)
    db.execute(delete(Session).where(Session.expires_at < now()))
    db.add(Session(token_hash=digest(token), csrf=csrf, user_id=user.id, expires_at=now()+timedelta(hours=12)))
    response.set_cookie('agro_session', token, httponly=True, secure=PRODUCTION, samesite='lax', max_age=43200, path='/')
    return csrf

def user_json(user): return dict(id=user.id, code=user.code, name=user.name, email=user.email, email_verified=user.verified, role=user.role, active=user.active, workspace_id=getattr(user,'workspace_id',None), workspace_role=getattr(user,'workspace_role',None))

def send_verification(user, token):
    url = f'{ORIGIN}/?verify={token}'
    send_account_email(user,'Email verification',f'Confirm your email within 24 hours:\n{url}\nIf you did not register, ignore this message.')


def send_account_email(user, subject, content, suffix=''):
    msg = EmailMessage()
    msg['Subject'] = 'Agro Qazaqstan — ' + subject
    msg['From'] = os.getenv('SMTP_FROM', 'noreply@agro.local')
    msg['To'] = user.email
    msg.set_content(content)
    if os.getenv('SMTP_HOST'):
        import ssl
        with smtplib.SMTP(os.environ['SMTP_HOST'], int(os.getenv('SMTP_PORT','587')), timeout=10) as server:
            server.starttls(context=ssl.create_default_context())
            if os.getenv('SMTP_USER'): server.login(os.environ['SMTP_USER'], os.environ['SMTP_PASSWORD'])
            server.send_message(msg)
    elif not PRODUCTION:
        outbox = DATA / 'outbox'
        outbox.mkdir(exist_ok=True)
        (outbox / f'{user.id}{"-"+suffix if suffix else ""}.eml').write_text(msg.as_string(), encoding='utf-8')
    else: raise RuntimeError('SMTP is required for account email in production')
