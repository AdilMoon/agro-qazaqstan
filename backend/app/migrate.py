"""Additive migrations, serialized with a PostgreSQL advisory transaction lock.
Stop local SQLite processes before upgrading. Back up the database first.
"""
from sqlalchemy import text, inspect, select
from sqlalchemy.orm import Session
from .db import Base, engine
from .models import SchemaVersion, User, Layer, AnalysisResult, JobOutbox
from .tenancy import ensure_personal
from . import monitor_models
from . import cloud_models
from . import agronomy_models  # Register season/work tables before create_all


def migrate():
    with engine.begin() as connection:
        if engine.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(842611)'))
            connection.execute(text('CREATE EXTENSION IF NOT EXISTS postgis'))
        Base.metadata.create_all(connection)
        additions = {'users': {'email_verification_required': 'BOOLEAN NOT NULL DEFAULT TRUE', 'deleted_at': 'TIMESTAMP'}, 'analysis_results': {'heartbeat_at': 'TIMESTAMP'}, 'layers': {
            'workspace_id': 'VARCHAR(36) REFERENCES workspaces(id)',
            'revision': 'INTEGER NOT NULL DEFAULT 1'}}
        for table, definitions in additions.items():
            columns = {c['name'] for c in inspect(connection).get_columns(table)}
            for name, definition in definitions.items():
                if name not in columns:
                    connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {definition}'))
        connection.execute(text('CREATE INDEX IF NOT EXISTS ix_layers_workspace_id ON layers(workspace_id)'))
        if engine.dialect.name == 'postgresql':
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_features_geometry_gist ON features USING GIST (geometry)'))
        with Session(bind=connection) as db:
            for user in db.scalars(select(User).where(User.deleted_at.is_(None))):
                workspace_id = ensure_personal(db, user)
                for layer in db.scalars(select(Layer).where(Layer.owner_id == user.id, Layer.workspace_id.is_(None))):
                    layer.workspace_id = workspace_id
            for job in db.scalars(select(AnalysisResult).where(AnalysisResult.status=='queued')):
                if not db.get(JobOutbox,job.id): db.add(JobOutbox(job_id=job.id))
            connection.execute(text("UPDATE analysis_results SET heartbeat_at=created_at WHERE status='running' AND heartbeat_at IS NULL"))
            for version in (1, 2, 3, 4, 5, 6, 7, 8, 9):
                if not db.get(SchemaVersion, version): db.add(SchemaVersion(version=version))
            db.flush()

if __name__ == '__main__': migrate()
