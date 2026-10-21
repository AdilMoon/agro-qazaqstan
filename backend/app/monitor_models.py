"""Private workflow around a scientific signal; acknowledgement remains independent."""
from sqlalchemy import String, Integer, Date, DateTime, ForeignKey, Text, JSON, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, now
from .models import uid


class MonitorCase(Base):
    __tablename__ = 'monitor_cases'
    __table_args__ = (CheckConstraint("status IN ('new','in_progress','resolved','dismissed')", name='ck_monitor_status'),)
    anomaly_id: Mapped[str] = mapped_column(ForeignKey('anomalies.id'), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default='new', index=True)
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'), nullable=True, index=True)
    due_date: Mapped[object | None] = mapped_column(Date, nullable=True, index=True)
    work_id: Mapped[str | None] = mapped_column(ForeignKey('field_work.id'), nullable=True, unique=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[object] = mapped_column(DateTime, default=now)


class MonitorEvent(Base):
    __tablename__ = 'monitor_events'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    anomaly_id: Mapped[str] = mapped_column(ForeignKey('monitor_cases.anomaly_id'), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)
