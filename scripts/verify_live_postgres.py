"""Read-only application smoke checks, apart from a temporary demo login/logout."""
import json
from pathlib import Path
import httpx

root = Path(__file__).resolve().parents[1]
checks = {}
with httpx.Client(base_url='http://127.0.0.1:8000', timeout=30) as client:
    def get(path):
        response = client.get(path)
        response.raise_for_status()
        checks[path] = response.status_code
        return response
    health = get('/api/health').json()
    assert health['database'] == 'postgresql/postgis'
    assert get('/api/health/ready').json()['status'] == 'ready'
    login = client.post('/api/auth/login', json={'email':'analyst@agro.example','password':'AgroDemo2026!'})
    login.raise_for_status()
    session = login.json()
    client.headers['X-CSRF-Token'] = session['csrf']
    client.headers['X-Workspace-ID'] = session['user']['workspace_id']
    try:
        assert get('/api/auth/me').json()['user']['id'] == session['user']['id']
        layers = get('/api/layers').json()['items']
        assert len(layers) == 10
        dashboard = get('/api/dashboard').json()
        assert dashboard['features'] == 60
        fields = get('/api/agronomy/fields?year=2026&limit=100').json()
        assert fields['total'] == 60
        with_season = [f for f in fields['items'] if f['season']]
        assert len(with_season) == 2
        for field in with_season:
            fid=field['id']
            assert get(f'/api/fields/{fid}/seasons').json()['total'] >= 1
            activity=get(f'/api/fields/{fid}/activity').json()
            assert activity['total'] >= 1
            get(f'/api/fields/{fid}/timeline')
        get('/api/agronomy/summary?year=2026')
        get('/api/agronomy/calendar?year=2026')
        jobs = get('/api/analyses').json()
        assert len(jobs) == 8
        completed = next(job for job in jobs if job['status'] == 'completed')
        preview = get(f'/api/analyses/{completed["id"]}/preview.png')
        assert preview.content.startswith(b'\x89PNG')
        reports=get('/api/reports').json()
        assert len(reports)==1
        for report in reports:
            report_file=get(f'/api/reports/{report["id"]}/download')
            assert report_file.content.startswith(b'%PDF') or report_file.content.startswith(b'PK')
        vector=next(layer for layer in layers if layer['kind']=='VEC')
        geojson=get(f'/api/layers/{vector["id"]}/features').json()
        assert geojson['features'][0]['geometry']['type'] in ('Polygon','MultiPolygon')
    finally:
        logout=client.post('/api/auth/logout')
        logout.raise_for_status()
result={'status':'passed','database':health['database'],'checks':checks,
        'fields':60,'seasons':2,'analyses':8,'reports':1}
(root/'.local-logs/postgres-smoke.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
