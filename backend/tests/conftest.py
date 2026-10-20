import os
import tempfile
from pathlib import Path

TEST_DIR=tempfile.mkdtemp(prefix='agro-tests-')
os.environ['DATA_DIR']=TEST_DIR
test_database=os.getenv('AGRO_TEST_DATABASE_URL')
if test_database:
    from sqlalchemy.engine import make_url
    target=make_url(test_database)
    if target.get_backend_name()!='postgresql' or not (target.database or '').endswith('_test'):
        raise RuntimeError('AGRO_TEST_DATABASE_URL must point to a disposable PostgreSQL database ending in _test')
os.environ['DATABASE_URL']=test_database or ('sqlite:///'+str(Path(TEST_DIR)/'test.db'))
os.environ['DEMO_MODE']='false'
os.environ['REDIS_URL']=''
os.environ['APP_ENV']='development'

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import SessionLocal,Base,engine
from app.models import User
from app.auth import hash_password,_buckets
from app.services import code

@pytest.fixture(autouse=True)
def database():
    if engine.dialect.name=='postgresql':
        from sqlalchemy import text
        with engine.begin() as connection: connection.execute(text('CREATE EXTENSION IF NOT EXISTS postgis'))
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine); _buckets.clear()
    with SessionLocal() as db:
        hashed=hash_password('TestingPassword123!')
        for role in ['ADM','ANL','FRM','GST']:
            db.add(User(code=code(db,f'USR-{role}'),name=role,email=f'{role.lower()}@example.com',role=role,verified=True,password_hash=hashed))
        db.commit()
    yield

@pytest.fixture
def client():
    with TestClient(app) as c: yield c

@pytest.fixture
def login(client):
    def do(role='ANL'):
        response=client.post('/api/auth/login',json={'email':f'{role.lower()}@example.com','password':'TestingPassword123!'})
        assert response.status_code==200,response.text
        client.headers['X-CSRF-Token']=response.json()['csrf']
        return response.json()['user']
    return do

@pytest.fixture
def polygon():
    return {'type':'FeatureCollection','features':[{'type':'Feature','geometry':{'type':'Polygon','coordinates':[[[69,51],[69.01,51],[69.01,51.01],[69,51.01],[69,51]]]},'properties':{'name':'Field','land_class':100}}]}
