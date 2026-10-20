"""Agronomic records are private to the workspace owning the field."""
from sqlalchemy import String, Integer, Date, DateTime, ForeignKey, Numeric, Text, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, now
from .models import uid

class CropSeason(Base):
    __tablename__='crop_seasons'
    __table_args__=(
        UniqueConstraint('feature_id','year',name='uq_field_season_year'),
        CheckConstraint('area_ha > 0',name='ck_season_area'),
        CheckConstraint('harvest_t IS NULL OR harvest_t >= 0',name='ck_season_harvest'),
        CheckConstraint("status IN ('planned','active','harvested','closed')",name='ck_season_status'),
    )
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    code: Mapped[str]=mapped_column(String(70),unique=True)
    feature_id: Mapped[str]=mapped_column(ForeignKey('features.id',ondelete='RESTRICT'),index=True)
    year: Mapped[int]=mapped_column(Integer,index=True)
    crop: Mapped[str]=mapped_column(String(30))
    variety: Mapped[str]=mapped_column(String(120),default='')
    area_ha: Mapped[object]=mapped_column(Numeric(12,3))
    sowing_date: Mapped[object | None]=mapped_column(Date,nullable=True)
    harvest_date: Mapped[object | None]=mapped_column(Date,nullable=True)
    harvest_t: Mapped[object | None]=mapped_column(Numeric(14,3),nullable=True)
    status: Mapped[str]=mapped_column(String(12),default='planned')
    notes: Mapped[str]=mapped_column(Text,default='')
    revision: Mapped[int]=mapped_column(Integer,default=1)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    created_at: Mapped[object]=mapped_column(DateTime,default=now)
    updated_at: Mapped[object]=mapped_column(DateTime,default=now)

class FieldWork(Base):
    __tablename__='field_work'
    __table_args__=(
        CheckConstraint('cost_kzt >= 0',name='ck_work_cost'),
        CheckConstraint('quantity IS NULL OR quantity > 0',name='ck_work_quantity'),
        CheckConstraint("status IN ('planned','in_progress','completed','cancelled')",name='ck_work_status'),
    )
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    code: Mapped[str]=mapped_column(String(70),unique=True)
    season_id: Mapped[str]=mapped_column(ForeignKey('crop_seasons.id',ondelete='RESTRICT'),index=True)
    kind: Mapped[str]=mapped_column(String(20))
    title: Mapped[str]=mapped_column(String(150))
    planned_date: Mapped[object]=mapped_column(Date,index=True)
    completed_on: Mapped[object | None]=mapped_column(Date,nullable=True)
    assignee_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'),nullable=True,index=True)
    status: Mapped[str]=mapped_column(String(12),default='planned',index=True)
    cost_kzt: Mapped[object]=mapped_column(Numeric(14,2),default=0)
    quantity: Mapped[object | None]=mapped_column(Numeric(14,3),nullable=True)
    unit: Mapped[str | None]=mapped_column(String(10),nullable=True)
    notes: Mapped[str]=mapped_column(Text,default='')
    revision: Mapped[int]=mapped_column(Integer,default=1)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    created_at: Mapped[object]=mapped_column(DateTime,default=now)
    updated_at: Mapped[object]=mapped_column(DateTime,default=now)
