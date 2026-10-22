import uuid
from sqlalchemy import String, Integer, Float, DateTime, Boolean, ForeignKey, JSON, Text, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator
from geoalchemy2 import Geometry
from geoalchemy2.elements import WKTElement
from geoalchemy2.shape import to_shape
from shapely.geometry import shape, mapping
from .db import Base, now

def uid(): return str(uuid.uuid4())

class SpatialGeometry(TypeDecorator):
    """Native PostGIS geometry in production; GeoJSON in standalone development."""
    impl = JSON
    cache_ok = True
    spatial_index = False  # GiST index is managed explicitly by migrate.py.
    def load_dialect_impl(self, dialect):
        # GeoAlchemy's PostgreSQL DDL hooks also inspect decorators without a dialect.
        if dialect is None:
            return Geometry('GEOMETRY', srid=4326, spatial_index=False)
        return dialect.type_descriptor(Geometry('GEOMETRY', srid=4326, spatial_index=False) if dialect.name == 'postgresql' else JSON())
    def process_bind_param(self, value, dialect):
        if value is None: return None
        return WKTElement(shape(value).wkt, srid=4326) if dialect.name == 'postgresql' else value
    def process_result_value(self, value, dialect):
        if value is None: return None
        return mapping(to_shape(value)) if dialect.name == 'postgresql' else value

class Counter(Base):
    __tablename__ = 'code_counters'
    prefix: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)

class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(3), default='FRM')
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verification_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default='true')
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class Workspace(Base):
    __tablename__ = 'workspaces'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(150))
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class Membership(Base):
    __tablename__ = 'memberships'
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    role: Mapped[str] = mapped_column(String(10), default='viewer')
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class Session(Base):
    __tablename__ = 'sessions'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[object] = mapped_column(DateTime, index=True)

class Verification(Base):
    __tablename__ = 'email_verifications'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    expires_at: Mapped[object] = mapped_column(DateTime)

class PasswordReset(Base):
    __tablename__ = 'password_resets'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), unique=True)
    expires_at: Mapped[object] = mapped_column(DateTime, index=True)

class Layer(Base):
    __tablename__ = 'layers'
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey('workspaces.id'), nullable=True, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    kind: Mapped[str] = mapped_column(String(3), default='VEC')
    access: Mapped[str] = mapped_column(String(4), default='INT', index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    description: Mapped[str] = mapped_column(Text, default='')
    region: Mapped[str] = mapped_column(String(100), default='Қазақстан')
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class Feature(Base):
    __tablename__ = 'features'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    layer_id: Mapped[str] = mapped_column(ForeignKey('layers.id', ondelete='CASCADE'), index=True)
    geometry: Mapped[dict] = mapped_column(SpatialGeometry())
    properties: Mapped[dict] = mapped_column(JSON, default=dict)
    area_ha: Mapped[float] = mapped_column(Float, default=0)
    land_class: Mapped[int] = mapped_column(Integer, default=100)

class RasterDataset(Base):
    __tablename__ = 'raster_datasets'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    layer_id: Mapped[str] = mapped_column(ForeignKey('layers.id', ondelete='CASCADE'), unique=True)
    path: Mapped[str] = mapped_column(Text)
    bands: Mapped[dict] = mapped_column(JSON)
    bounds: Mapped[list] = mapped_column(JSON)
    crs: Mapped[str] = mapped_column(String(100))
    scale: Mapped[float] = mapped_column(Float, default=1)
    acquired_at: Mapped[str] = mapped_column(String(10))

class AnalysisResult(Base):
    __tablename__ = 'analysis_results'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(70), unique=True)
    layer_id: Mapped[str] = mapped_column(ForeignKey('layers.id'), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    index_name: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(16), default='queued', index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    statistics: Mapped[dict] = mapped_column(JSON, default=dict)
    output_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)
    heartbeat_at: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[object | None] = mapped_column(DateTime, nullable=True)

class Anomaly(Base):
    __tablename__ = 'anomalies'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(70), unique=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey('analysis_results.id'), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class Report(Base):
    __tablename__ = 'reports'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    title: Mapped[str] = mapped_column(String(150))
    format: Mapped[str] = mapped_column(String(5))
    path: Mapped[str] = mapped_column(Text)
    parameters: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class AuditLog(Base):
    __tablename__ = 'audit_logs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80))
    object_code: Mapped[str] = mapped_column(String(80), default='')
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[object] = mapped_column(DateTime, default=now, index=True)

class JobOutbox(Base):
    __tablename__ = 'job_outbox'
    job_id: Mapped[str] = mapped_column(ForeignKey('analysis_results.id'), primary_key=True)
    next_attempt_at: Mapped[object] = mapped_column(DateTime, default=now, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)

class IdempotencyKey(Base):
    __tablename__ = 'idempotency_keys'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str] = mapped_column(ForeignKey('analysis_results.id'))
    created_at: Mapped[object] = mapped_column(DateTime, default=now)

class SchemaVersion(Base):
    __tablename__ = 'schema_versions'
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    applied_at: Mapped[object] = mapped_column(DateTime, default=now)
