"""Explicitly populate the local demo workspace with real Sentinel-2 data.

Uses the documented demo analyst account, never a PostgreSQL administrator password.
Run with --execute; existing scene/area imports and analyses are reused.
"""
import argparse
import calendar
import json
import time
from pathlib import Path
import httpx


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--year',type=int,default=2026)
    args=parser.parse_args()
    if not args.execute:
        print('Plan: import up to 12 real scenes, April–September, Ақмола and Қостанай, into the local demo analyst workspace. Add --execute to run.')
        return
    records=[]
    output=Path(__file__).resolve().parents[1]/'documentation'/'satellite-import-verification.json'
    output.parent.mkdir(exist_ok=True)
    with httpx.Client(base_url='http://127.0.0.1:8000/api',timeout=300) as client:
        health=client.get('/health').json()
        assert health['demo'] and health['database']=='postgresql/postgis', 'Requires local PostgreSQL demo mode'
        auth=client.post('/auth/login',json={'email':'analyst@agro.example','password':'AgroDemo2026!'})
        auth.raise_for_status();session=auth.json()
        client.headers.update({'X-CSRF-Token':session['csrf'],'X-Workspace-ID':session['user']['workspace_id']})
        presets=client.get('/satellites/presets').json()['items']
        before=client.get('/layers',params={'limit':1}).json()['total']
        for area in [p for p in presets if p['id'] in ('akmola','kostanay')]:
            for month in range(4,10):
                search=client.post('/satellites/search',json={'bbox':area['bbox'],'date_from':f'{args.year}-{month:02}-01',
                    'date_to':f'{args.year}-{month:02}-{calendar.monthrange(args.year,month)[1]}','cloud_cover':15,'limit':30})
                search.raise_for_status()
                scenes=sorted(search.json()['items'],key=lambda s:s['cloud_cover'] if s['cloud_cover'] is not None else 100)
                if not scenes:
                    print(json.dumps({'region':area['name'],'month':month,'status':'no scenes'},ensure_ascii=False),flush=True);continue
                scene=scenes[0]
                response=client.post('/satellites/imports',json={'item_id':scene['id'],'bbox':area['bbox'],'region':area['name']})
                if response.status_code!=200:
                    print(json.dumps({'region':area['name'],'month':month,'error':response.text},ensure_ascii=False),flush=True);continue
                layer=response.json()['layer']
                assert layer['demo'] is False
                jobs=client.get('/analyses').json()
                job=next((j for j in jobs if j['layer_id']==layer['id'] and j['index']=='NDVI' and j['status']!='failed'),None)
                if not job:
                    analysis=client.post('/analyses',json={'layer_id':layer['id'],'index':'NDVI'})
                    analysis.raise_for_status();job=analysis.json()
                record={'layer_id':layer['id'],'scene_id':scene['id'],'region':area['name'],'date':layer['metadata']['acquired_at'],
                    'clear_percent':layer['metadata']['clear_percent'],'analysis_id':job['id'],'already_imported':response.json()['already_imported']}
                records.append(record);output.write_text(json.dumps({'before_layers':before,'items':records},ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps(record,ensure_ascii=False),flush=True)
        for record in records:
            deadline=time.monotonic()+90
            while True:
                job=client.get('/analyses/'+record['analysis_id']).json()
                if job['status'] in ('completed','failed','cancelled') or time.monotonic()>deadline: break
                time.sleep(1)
            record.update(analysis_status=job['status'],mean_ndvi=job.get('statistics',{}).get('mean'))
            if job['status']=='completed':
                stats=job['statistics']
                assert -1<=stats['min']<=stats['mean']<=stats['max']<=1, 'Unexpected NDVI range'
        after=client.get('/layers',params={'limit':1}).json()['total']
        result={'before_layers':before,'after_layers':after,'real_scenes':len(records),'items':records}
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'before_layers':before,'after_layers':after,'real_scenes':len(records),
            'completed_ndvi':sum(r['analysis_status']=='completed' for r in records)},ensure_ascii=False),flush=True)


if __name__=='__main__': main()
