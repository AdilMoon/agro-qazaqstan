import csv
import io
from decimal import Decimal
from test_agronomy import field, season, work, transition


def test_calendar_filters_counts_pagination_and_field_details(client, login, polygon):
    user = login()
    _, fid = field(client, polygon)
    s = season(client, fid)
    first = work(client, s['id'], title='Inspect wheat', assignee_id=user['id'])
    second = work(client, s['id'], title='Second visit', planned_date='2025-06-01', cost_kzt='10.25')
    second = transition(client, 'field-work', second, 'cancelled')
    page = client.get('/api/agronomy/calendar?year=2025&limit=1').json()
    assert page['total'] == 2 and len(page['items']) == 1
    assert page['days'] == {'2025-05-01':1,'2025-06-01':1}
    assert client.get('/api/agronomy/calendar?year=2025&month=5&day=1').json()['total'] == 1
    assert client.get('/api/agronomy/calendar?year=2025&month=5&day=2').json()['days'] == {'2025-05-01':1}
    assert client.get('/api/agronomy/calendar?year=2025&month=2&day=30').status_code == 422
    assert client.get('/api/agronomy/calendar?year=2025&day=1').status_code == 422
    row = page['items'][0]
    assert row['id'] == first['id'] and row['field_id'] == fid and row['field_name'] == 'Field'
    assert row['is_overdue'] and row['can_edit'] and row['assignee_name'] == 'ANL'
    assert page['counts'] == {'planned':1,'in_progress':0,'completed':0,'cancelled':1,'overdue':1}
    assert Decimal(page['cost_kzt']) == Decimal('25000.50')
    assert client.get('/api/agronomy/calendar?year=2025&offset=1&limit=1').json()['items'][0]['id'] == second['id']
    for query in ('month=5', 'q=inspect', 'q=Field', 'status=planned', 'overdue=true', 'assignee_id='+user['id']):
        expected = 2 if query == 'q=Field' else 1
        assert client.get('/api/agronomy/calendar?year=2025&'+query).json()['total'] == expected,query
    assert client.get('/api/agronomy/calendar?year=2025&q=%25').json()['total'] == 0
    assert client.get('/api/agronomy/calendar?year=2026').json()['total'] == 0
    detail = client.get(f'/api/agronomy/fields/{fid}?year=2025').json()
    assert detail['id'] == fid and detail['season']['id'] == s['id']
    assert client.get('/api/agronomy/calendar?year=2025&month=13').status_code == 422
    assert client.get('/api/agronomy/calendar?year=2025&status=invalid').status_code == 422


def test_calendar_business_records_remain_private(client, login, polygon):
    login('ANL')
    _, fid = field(client, polygon, 'PUB')
    s = season(client, fid); work(client, s['id'])
    login('FRM')
    assert client.get('/api/agronomy/calendar?year=2025').json()['total'] == 0
    assert len(list(csv.reader(io.StringIO(client.get('/api/agronomy/calendar/export?year=2025').content.decode('utf-8-sig'))))) == 1
    assert client.get(f'/api/agronomy/fields/{fid}?year=2025').status_code == 404
    login('GST')
    assert client.get('/api/agronomy/calendar?year=2025').status_code == 403
    assert client.get('/api/agronomy/calendar/export?year=2025').status_code == 403


def test_calendar_viewer_and_workspace_header(client, login, polygon):
    login()
    wid = client.post('/api/workspaces',json={'name':'Calendar test'}).json()['id']
    client.headers['X-Workspace-ID'] = wid
    _, fid = field(client,polygon); s = season(client,fid); work(client,s['id'])
    assert client.post(f'/api/workspaces/{wid}/members',json={'email':'frm@example.com','role':'viewer'}).status_code == 201
    del client.headers['X-Workspace-ID']; login('FRM')
    assert client.get('/api/agronomy/calendar?year=2025').json()['total'] == 0
    client.headers['X-Workspace-ID'] = wid
    page = client.get('/api/agronomy/calendar?year=2025').json()
    assert page['total'] == 1 and not page['items'][0]['can_edit']
    assert not client.get(f'/api/agronomy/fields/{fid}?year=2025').json()['can_edit']


def test_csv_roundtrip_injection_filter_and_limit(client, login, polygon, monkeypatch):
    login(); _,fid = field(client,polygon); s = season(client,fid)
    work(client,s['id'],title='=1+1',notes='@command,\n"quoted"')
    work(client,s['id'],title='Normal',planned_date='2025-06-01')
    response = client.get('/api/agronomy/calendar/export?year=2025&month=5')
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    assert len(rows) == 1 and rows[0]['title'] == "'=1+1"
    assert rows[0]['notes'] == "'@command,\n\"quoted\""
    monkeypatch.setattr('app.calendar.EXPORT_LIMIT',1)
    assert client.get('/api/agronomy/calendar/export?year=2025').status_code == 413
