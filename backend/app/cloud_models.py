"""Bounded durable storage and rate limits for the educational serverless deployment."""
from sqlalchemy import Column, String, Integer, LargeBinary, DateTime
from .db import Base, now


class CloudFile(Base):
    __tablename__ = 'cloud_files'
    id = Column(String(36), primary_key=True)
    content = Column(LargeBinary, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=now, nullable=False)


class RateBucket(Base):
    __tablename__ = 'rate_buckets'
    key = Column(String(64), primary_key=True)
    count = Column(Integer, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
