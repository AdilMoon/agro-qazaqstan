"""One-time local migration. Run with both API and workers stopped.

Passwords are supplied through process environment, never command arguments.
The destination must contain only the already-created empty project schema.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DATA_DIR'] = str(ROOT / 'backend/data')
os.environ['DATABASE_URL'] = 'sqlite:///' + str(ROOT / 'backend/data/agro.db')

from sqlalchemy import create_engine, select, text, func
from sqlalchemy.engine import URL
from psycopg import sql
from app.db import Base
from app import models, agronomy_models

STATUS = ROOT / '.local-logs/postgres-migration.json'
OLD_ROOT = Path('D:/CodexRuntime/agro-monitor-20261001/project')


def canonical(row):
    return json.dumps(dict(row), sort_keys=True, ensure_ascii=False, default=str, separators=(',', ':'))


def remap_files(table, rows):
    file_column = {'raster_datasets': 'path', 'analysis_results': 'output_path', 'reports': 'path'}.get(table)
    for row in rows:
        if file_column and row[file_column]:
            original = Path(row[file_column])
            # The legacy directory remains a junction; canonicalize to the new project.
            resolved = original.resolve()
            if not resolved.is_file():
                raise RuntimeError(f'Missing file for {table}: {original.name}')
            row[file_column] = str(resolved)
    return rows


def run():
    password = os.environ['AGRO_ADMIN_PASSWORD']
    app_password = os.environ['AGRO_APP_PASSWORD']
    admin_url = URL.create('postgresql+psycopg', username='postgres', password=password,
                           host='127.0.0.1', port=5433, database='agro_qazaqstan')
    target = create_engine(admin_url, hide_parameters=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = ROOT / 'backups' / ('postgres-switch-' + stamp)
    backup.mkdir(parents=True, exist_ok=False)
    source_path = ROOT / 'backend/data/agro.db'
    snapshot = backup / 'agro-before-postgres.sqlite'
    with sqlite3.connect(f'file:{source_path.as_posix()}?mode=ro', uri=True) as source_db:
        with sqlite3.connect(snapshot) as backup_db:
            source_db.backup(backup_db)
            assert backup_db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert not backup_db.execute('PRAGMA foreign_key_check').fetchall()
    source = create_engine('sqlite:///' + str(snapshot))
    tables = Base.metadata.sorted_tables
    expected = {}
    with source.connect() as connection:
        for table in tables:
            expected[table.name] = remap_files(table.name, [dict(row) for row in connection.execute(select(table)).mappings()])
    if any(row['status'] in ('running', 'queued') for row in expected['analysis_results']):
        raise RuntimeError('Finish or cancel pending analyses before migration.')
    with target.connect() as connection:
        version = int(connection.scalar(text('SHOW server_version_num')))
        if not 170000 <= version < 180000:
            raise RuntimeError('Expected PostgreSQL 17 on port 5433.')
        if connection.scalar(text("SELECT count(*) FROM pg_roles WHERE rolname='agro_app'")):
            raise RuntimeError('Role agro_app already exists. Review before reusing it.')
        for table in tables:
            count = connection.scalar(select(func.count()).select_from(table))
            if table.name != 'schema_versions' and count:
                raise RuntimeError(f'Destination table {table.name} is not empty. No data overwritten.')
    dump_env = {**os.environ, 'PGPASSWORD': password}
    dump = subprocess.run([
        'D:/PostgreSQL/bin/pg_dump.exe', '-h', '127.0.0.1', '-p', '5433', '-U', 'postgres',
        '-w', '-d', 'agro_qazaqstan', '--format=custom', '-f', str(backup / 'postgres-before.dump'),
    ], env=dump_env, capture_output=True)
    if dump.returncode:
        raise RuntimeError('Could not back up destination PostgreSQL database.')
    with target.begin() as connection:
        connection.execute(text('SELECT pg_advisory_xact_lock(842611)'))
        # Check again inside the copy transaction, after acquiring the migration lock.
        for table in tables:
            if table.name != 'schema_versions' and connection.scalar(select(func.count()).select_from(table)):
                raise RuntimeError('Destination changed during preflight; copy cancelled.')
        connection.execute(Base.metadata.tables['schema_versions'].delete())
        for table in tables:
            rows = expected[table.name]
            for offset in range(0, len(rows), 250):
                connection.execute(table.insert(), rows[offset:offset + 250])
            actual = [canonical(row) for row in connection.execute(select(table)).mappings()]
            if sorted(actual) != sorted(canonical(row) for row in rows):
                raise RuntimeError(f'Row verification mismatch in {table.name}. Entire copy rolled back.')
        connection.execute(text(
            "SELECT setval(pg_get_serial_sequence('public.audit_logs','id'), "
            "coalesce(max(id),1), count(*)>0) FROM audit_logs"
        ))
        invalid = connection.scalar(text('SELECT count(*) FROM features WHERE NOT ST_IsValid(geometry) OR ST_SRID(geometry) <> 4326'))
        if invalid:
            raise RuntimeError('Invalid geometry after migration.')
        # Role creation, grants and ownership changes share the data-copy transaction.
        with connection.connection.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE ROLE agro_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD {}").format(sql.Literal(app_password)))
            cursor.execute('GRANT CONNECT ON DATABASE agro_qazaqstan TO agro_app')
            cursor.execute('GRANT USAGE, CREATE ON SCHEMA public TO agro_app')
            for table in tables:
                cursor.execute(sql.SQL('ALTER TABLE public.{} OWNER TO agro_app').format(sql.Identifier(table.name)))
    app_engine = create_engine(URL.create(
        'postgresql+psycopg', username='agro_app', password=app_password,
        host='127.0.0.1', port=5433, database='agro_qazaqstan'), hide_parameters=True)
    with app_engine.connect() as connection:
        assert connection.scalar(text('SELECT current_user')) == 'agro_app'
        assert connection.scalar(text('SELECT ST_SRID(ST_Transform(ST_SetSRID(ST_MakePoint(71.43,51.13),4326),3857))')) == 3857
        privileges = connection.execute(text("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user")).one()
        assert not any(privileges)
    result = {
        'status': 'copied', 'postgres_version': version, 'database': 'agro_qazaqstan',
        'host': '127.0.0.1', 'port': 5433, 'app_user': 'agro_app',
        'backup_dir': str(backup), 'sqlite_sha256': hashlib.sha256(snapshot.read_bytes()).hexdigest(),
        'tables': {name: len(rows) for name, rows in expected.items()},
        'rows_verified': True, 'geometry_verified': True, 'application_role_verified': True,
        'project_root': str(ROOT),
    }
    STATUS.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('Migration verified. Tables:', len(tables), 'Rows:', sum(map(len, expected.values())))


if __name__ == '__main__':
    try:
        run()
    except Exception as error:
        # SQLAlchemy exceptions can contain INSERT values; never log source rows or secrets.
        result = {'status': 'error', 'error_type': type(error).__name__}
        if isinstance(error, RuntimeError):
            result['message'] = str(error)
        else:
            original = getattr(error, 'orig', error)
            result['sqlstate'] = getattr(original, 'sqlstate', None)
            result['message'] = 'Migration failed; inspect the error type and SQLSTATE. Credentials and rows were withheld.'
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        STATUS.write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(result['message'])
        sys.exit(1)
