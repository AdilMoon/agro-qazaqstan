from sqlalchemy import select
from app.db import SessionLocal
from app.models import AuditLog
from test_agronomy import field, season, work, transition


def test_activity_events_filters_and_safe_details(client, login, polygon):
    user = login()
    _, fid = field(client, polygon)
    s = season(client, fid)
    w = work(client, s['id'])
    transition(client, 'field-work', w, 'in_progress')
    result = client.patch('/api/seasons/' + s['id'], json={
        'year': 2025, 'crop': 'barley', 'area_ha': '50.000', 'notes': 'private note',
        'expected_revision': 1,
    })
    assert result.status_code == 200
    url = f'/api/fields/{fid}/activity'
    response = client.get(url)
    assert response.status_code == 200, response.text
    assert 'no-store' in response.headers['cache-control']
    data = response.json()
    assert data['total'] == 4 and len(data['items']) == 4
    assert data['items'][0]['changed_fields'] == ['crop', 'notes']
    assert data['items'][0]['actor_name'] == user['name']
    assert data['items'][0]['created_at'].endswith('Z')
    assert data['items'][1]['previous_status'] == 'planned'
    assert data['items'][1]['status'] == 'in_progress'
    assert 'private note' not in response.text and 'details' not in data['items'][0]
    assert client.get(url + '?kind=work').json()['total'] == 2
    assert client.get(url + '?year=2024').json()['total'] == 0
    for query in ('?limit=101', '?limit=0', '?before_id=0', '?kind=anything', '?year=1800'):
        assert client.get(url + query).status_code == 422


def test_activity_cursor_stays_stable_when_events_arrive(client, login, polygon):
    login()
    _, fid = field(client, polygon)
    s = season(client, fid)
    w = work(client, s['id'])
    url = f'/api/fields/{fid}/activity'
    first = client.get(url + '?limit=1').json()
    transition(client, 'field-work', w, 'in_progress')
    second = client.get(url, params={'limit': 1, 'before_id': first['next_before_id']}).json()
    assert second['items'][0]['action'] == 'season.created'
    assert second['items'][0]['id'] < first['items'][0]['id']
    assert second['next_before_id'] is None
    assert second['total'] == 3
    assert client.get(url + '?before_id=1').json()['items'] == []


def test_activity_scope_ignores_other_field_workspace_and_non_agronomic_events(client, login, polygon):
    user = login()
    _, fid = field(client, polygon, 'PUB')
    s = season(client, fid)
    _, other_field = field(client, polygon)
    season(client, other_field)
    with SessionLocal() as db:
        db.add(AuditLog(actor_id=user['id'], action='season.updated', object_code=s['code'],
                        details={'workspace_id': 'other-workspace'}))
        db.add(AuditLog(actor_id=user['id'], action='auth.sensitive', object_code=s['code'],
                        details={'workspace_id': user['workspace_id'], 'secret': 'must-not-leak'}))
        db.commit()
    url = f'/api/fields/{fid}/activity'
    assert client.get(url).json()['total'] == 1
    login('FRM')
    assert client.get(url).status_code == 404
    login('GST')
    assert client.get(url).status_code == 403


def test_activity_viewer_and_legacy_records(client, login, polygon):
    user = login()
    wid = client.post('/api/workspaces', json={'name': 'Activity farm'}).json()['id']
    client.post(f'/api/workspaces/{wid}/members', json={'email': 'frm@example.com', 'role': 'viewer'})
    client.headers['X-Workspace-ID'] = wid
    _, fid = field(client, polygon)
    s = season(client, fid)
    with SessionLocal() as db:
        event = db.scalar(select(AuditLog).where(AuditLog.object_code == s['code']))
        event.actor_id = 'deleted-user'
        event.details = {'workspace_id': wid, 'changed_fields': ['notes', 'secret', {'bad': 1}]}
        db.commit()
    client.headers.pop('X-Workspace-ID')
    login('FRM')
    client.headers['X-Workspace-ID'] = wid
    row = client.get(f'/api/fields/{fid}/activity').json()['items'][0]
    assert row['actor_name'] is None and row['changed_fields'] == ['notes']
    assert client.get(f'/api/fields/{fid}/activity?kind=work').json()['items'] == []
