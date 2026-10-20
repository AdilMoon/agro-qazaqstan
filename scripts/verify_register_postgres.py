"""Verify the register against native PostGIS in a rolled-back isolated schema.

Run from backend with DATABASE_URL supplied by the local credential loader.
This never starts the application lifespan, runs migrations or drops public tables.
"""
import csv
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from sqlalchemy import MetaData, text, select, func
from sqlalchemy.orm import Session
from app.db import engine
from app.models import User, Workspace, Layer, Feature
from app.agronomy_models import CropSeason
from app.field_register import RegisterFilters, fields, export_fields


def verify(extra_tables=(), extra_checks=None):
    if engine.dialect.name != 'postgresql':
        raise RuntimeError('This verification requires PostgreSQL with PostGIS')
    checks = []
    with engine.connect() as raw:
        transaction = raw.begin()
        try:
            # Connection-private temporary tables require no CREATE DATABASE/SCHEMA grant.
            raw.exec_driver_sql('CREATE TEMPORARY TABLE agro_verify_marker (id integer) ON COMMIT DROP')
            connection = raw.execution_options(schema_translate_map={None: 'pg_temp'})
            tables = [User.__table__, Workspace.__table__, Layer.__table__, Feature.__table__, CropSeason.__table__, *extra_tables]
            temporary = MetaData()
            for table in tables:
                clone = table.to_metadata(temporary, schema='pg_temp')
                clone._prefixes = ['TEMPORARY']
            temporary.create_all(connection)
            with Session(bind=connection) as db:
                db.add(User(id='verify-user', code='VERIFY', name='Verifier', email='verify@example.invalid', password_hash='unused', role='ANL'))
                db.flush()
                db.add_all([Workspace(id=wid, name=wid, owner_id='verify-user') for wid in ['mine','other']])
                db.flush()
                db.add_all([Layer(id=wid, code=wid, name=wid, owner_id='verify-user', workspace_id=wid,
                    access='PUB', region='Ақмола' if wid=='mine' else 'Hidden') for wid in ['mine','other']])
                db.flush()
                geometry = {'type':'Polygon','coordinates':[[[69,51],[69.01,51],[69.01,51.01],[69,51.01],[69,51]]]}
                db.add_all([
                    Feature(id='alpha', layer_id='mine', geometry=geometry, properties={'name':'Alpha_%'}, area_ha=20),
                    Feature(id='beta', layer_id='mine', geometry=geometry, properties={'name':' =1+1'}, area_ha=10),
                    Feature(id='hidden', layer_id='other', geometry=geometry, properties={'name':'Hidden'}, area_ha=999),
                ])
                db.flush()
                db.add(CropSeason(id='season', code='VERIFY-SEASON', feature_id='alpha', year=2026,
                    crop='wheat', area_ha=15, created_by='verify-user', status='active'))
                db.flush()
                user = SimpleNamespace(id='verify-user', workspace_id='mine', workspace_role='owner', role='ANL')
                def page(**kwargs):
                    return fields(f=RegisterFilters(year=2026, **kwargs), offset=0, limit=1, user=user, db=db)
                result = page()
                assert result['total']==2 and result['area_ha']==30 and len(result['items'])==1
                assert result['counts']['active']==result['counts']['no_season']==1
                assert result['regions']==['Ақмола']
                checks.append('workspace-scoped totals, counts and regions before pagination')
                assert page(crop='wheat', status='active', region='Ақмола')['items'][0]['id']=='alpha'
                assert page(status='no_season')['items'][0]['id']=='beta'
                assert page(crop='wheat', status='no_season')['total']==0
                checks.append('combined filters, absent seasons and empty selection')
                assert page(q='_%')['items'][0]['id']=='alpha' and page(q='_%')['total']==1
                checks.append('literal JSON-name search with PostgreSQL ILIKE')
                assert page(sort='area_desc')['items'][0]['id']=='alpha'
                assert page(sort='area_asc')['items'][0]['id']=='beta'
                checks.append('stable area sorting')
                response = export_fields(f=RegisterFilters(year=2026, sort='area_desc'), user=user, db=db)
                rows = list(csv.DictReader(io.StringIO(response.body.decode('utf-8-sig'))))
                assert [row['field_id'] for row in rows]==['alpha','beta']
                assert rows[1]['field_name']=="' =1+1" and rows[0]['region']=='Ақмола'
                checks.append('complete ordered UTF-8 CSV and formula escaping')
                assert page(sort='area_desc')['items'][0]['geometry']['type']=='Polygon'
                assert db.scalar(select(func.ST_SRID(Feature.geometry)).where(Feature.id=='alpha'))==4326
                checks.append('native PostGIS geometry round trip and SRID')
                if extra_checks:
                    checks.extend(extra_checks(db, user))
        finally:
            transaction.rollback()
    # Verify cleanup on a fresh connection, without the schema translation.
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT to_regclass('pg_temp.users')")) is None
        assert connection.scalar(text("SELECT to_regclass('pg_temp.agro_verify_marker')")) is None
        version = connection.scalar(text('SHOW server_version'))
        postgis = connection.scalar(text('SELECT postgis_lib_version()'))
    print(json.dumps({'status':'passed','postgresql':version,'postgis':postgis,
        'checks':checks, 'temporary_tables_rolled_back':True}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    verify()
