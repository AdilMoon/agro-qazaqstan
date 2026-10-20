from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from app.db import SessionLocal
from app.models import Layer, Report, User
from test_api import create


def seed_reports(owner_id, path, layer_ids=()):
    with SessionLocal() as db:
        other = db.scalar(select(User).where(User.role == 'FRM'))
        for i in range(15):
            db.add(Report(id=f'archive-{i:02}', code=f'RPT-TEST-{i:02}', owner_id=owner_id,
                          title='Өсімдік_% есебі' if i == 0 else f'Harvest {i:02}',
                          format='pdf' if i % 2 == 0 else 'xlsx', path=str(path),
                          parameters={'layer_ids': list(layer_ids)},
                          created_at=datetime(2026, 10, 1 if i < 5 else 2, 23, 59, 59, 999999)))
        db.add(Report(id='other-report', code='OTHER', owner_id=other.id, title='Hidden',
                      format='pdf', path=str(path), parameters={'layer_ids': []}))
        db.commit()


def test_archive_search_pagination_and_validation(client, login, tmp_path):
    user = login()
    path = tmp_path/'report.pdf'; path.write_bytes(b'%PDF test')
    seed_reports(user['id'], path)
    page = client.get('/api/report-center?limit=4').json()
    assert page['total'] == 15 and page['counts'] == {'pdf': 8, 'xlsx': 7}
    assert [r['id'] for r in page['items']] == ['archive-14', 'archive-13', 'archive-12', 'archive-11']
    assert page['items'][0]['size_bytes'] == 9 and page['items'][0]['status'] == 'ready'
    assert 'path' not in page['items'][0] and 'parameters' not in page['items'][0]
    second = client.get('/api/report-center?limit=4&offset=4').json()
    assert not {r['id'] for r in page['items']} & {r['id'] for r in second['items']}
    assert client.get('/api/report-center?sort=oldest&limit=1').json()['items'][0]['id'] == 'archive-00'
    assert client.get('/api/report-center', params={'q':'_%'}).json()['total'] == 1
    assert client.get('/api/report-center', params={'q':'  harvest  '}).json()['total'] == 14
    assert client.get('/api/report-center?q=RPT-TEST-14&format=pdf').json()['total'] == 1
    filtered = client.get('/api/report-center?date_from=2026-10-01&date_to=2026-10-01&format=pdf').json()
    assert filtered['total'] == 3 and filtered['counts'] == {'pdf': 3}
    assert client.get('/api/report-center?offset=100').json()['items'] == []
    for query in ['limit=51', 'limit=0', 'offset=-1', 'sort=bad', 'format=csv',
                  'date_from=bad', 'date_from=2026-10-02&date_to=2026-10-01', 'q='+'a'*151]:
        assert client.get('/api/report-center?'+query).status_code == 422
    assert isinstance(client.get('/api/reports').json(), list)  # legacy API contract
    assert client.get('/api/report-center/other-report').status_code == 404
    login('ADM')
    assert client.get('/api/report-center').json()['total'] == 0  # personal even for an admin
    assert client.get('/api/report-center/other-report').status_code == 200


def test_archive_source_acl_and_missing_file(client, login, polygon, tmp_path):
    user = login()
    layer = create(client, polygon, 'INT')
    path = tmp_path/'report.pdf'; path.write_bytes(b'%PDF test')
    seed_reports(user['id'], path, [layer['id'], layer['id']])
    detail = client.get('/api/report-center/archive-00').json()
    assert detail['layer_count'] == 1 and detail['restricted_sources'] == 0
    assert detail['sources'][0]['name'] == layer['name']
    path.unlink()
    assert client.get('/api/report-center/archive-00').json()['status'] == 'missing'
    assert client.get('/api/reports/archive-00/download').status_code == 410
    path.write_bytes(b'%PDF test')
    with SessionLocal() as db:
        db.get(Layer, layer['id']).access = 'CONF'; db.commit()
    detail = client.get('/api/report-center/archive-00').json()
    assert detail['status'] == 'restricted' and detail['sources'] == []
    assert detail['restricted_sources'] == 1 and detail['size_bytes'] is None
    assert client.get('/api/reports/archive-00/download').status_code == 404
    # The same source becomes accessible again; no stale availability is persisted.
    with SessionLocal() as db:
        db.get(Layer, layer['id']).access = 'INT'; db.commit()
    assert client.get('/api/report-center/archive-00').json()['status'] == 'ready'
    assert client.get('/api/reports/archive-00/download').content == b'%PDF test'
    with SessionLocal() as db:
        report = db.get(Report, 'archive-00')
        report.parameters = {'layer_ids': ['deleted-layer']}
        db.commit()
    assert client.get('/api/report-center/archive-00').json()['status'] == 'restricted'


def test_archive_workspace_switch_and_auth(client, login, polygon, tmp_path):
    assert client.get('/api/report-center').status_code == 401
    assert client.get('/api/report-center/not-found').status_code == 401
    user = login()
    layer = create(client, polygon, 'INT')
    path = tmp_path/'report.pdf'; path.write_bytes(b'%PDF test')
    seed_reports(user['id'], path, [layer['id']])
    workspace = client.post('/api/workspaces', json={'name':'Another workspace'}).json()
    client.headers['X-Workspace-ID'] = workspace['id']
    result = client.get('/api/report-center').json()
    assert result['total'] == 15 and all(r['status']=='restricted' for r in result['items'])
    assert client.get('/api/report-center/archive-00').json()['sources'] == []
    assert client.get('/api/reports/archive-00/download').status_code == 404
    client.headers['X-Workspace-ID'] = user['workspace_id']
    assert client.get('/api/report-center/archive-00').json()['status'] == 'ready'
