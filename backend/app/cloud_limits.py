"""Shared, atomic fixed-window rate limiting without a Redis daemon."""
import hashlib
import calendar
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import delete
from .db import SessionLocal, now
from .cloud_models import RateBucket


def database_rate_limit(key, limit, window):
    from sqlalchemy.dialects.postgresql import insert
    current = now()
    # Window identity is part of the hashed key, so multiple workers increment one row.
    epoch = calendar.timegm(current.utctimetuple()) // window
    digest = hashlib.sha256(f'{key}:{window}:{epoch}'.encode()).hexdigest()
    try:
        with SessionLocal() as db:
            db.execute(delete(RateBucket).where(RateBucket.expires_at < current))
            statement = insert(RateBucket).values(key=digest, count=1, expires_at=current+timedelta(seconds=window))
            count = db.scalar(statement.on_conflict_do_update(index_elements=[RateBucket.key],
                              set_={'count': RateBucket.count+1}).returning(RateBucket.count))
            db.commit()
    except Exception:
        raise HTTPException(503, 'Rate limiter unavailable') from None
    if count > limit:
        raise HTTPException(429, 'Too many requests; try again later', headers={'Retry-After': str(window)})
