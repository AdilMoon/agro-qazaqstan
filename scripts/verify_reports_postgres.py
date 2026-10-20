"""Exercise report queries in connection-private PostgreSQL tables, then roll back."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from verify_register_postgres import verify
from app.models import Report
from app.report_center import archive, detail


def check_reports(db, user):
    with TemporaryDirectory(prefix='verify-reports-', dir=Path(__file__).resolve().parents[1]/'backend/data') as folder:
        path = Path(folder)/'fixture.pdf'
        path.write_bytes(b'%PDF test fixture')
        for i in range(4):
            db.add(Report(id=f'report-{i}', code=f'RPT-VERIFY-{i}', owner_id=user.id,
                          title='Өсімдік_% есебі' if i == 0 else f'Report {i}',
                          format='pdf' if i < 2 else 'xlsx', path=str(path),
                          parameters={'layer_ids':['mine']},
                          created_at=datetime(2026, 10, 21, 23, 59, 59, 999999)))
        db.flush()
        def page(**filters):
            args=dict(q='',format=None,date_from=None,date_to=None,sort='newest',offset=0,limit=2,user=user,db=db)
            return archive(**(args | filters))
        result=page()
        assert result['total']==4 and result['counts']=={'pdf':2,'xlsx':2}
        assert [item['id'] for item in result['items']]==['report-3','report-2']
        assert [item['id'] for item in page(offset=2)['items']]==['report-1','report-0']
        assert page(q='_%')['total']==1 and page(q=' өсімдік ')['total']==1
        assert page(format='pdf',date_from=datetime(2026,10,21).date(),date_to=datetime(2026,10,21).date())['total']==2
        stranger=SimpleNamespace(id='someone-else',role='ANL',workspace_id='mine')
        assert page(user=stranger)['total']==0
        record=detail('report-0',user=user,db=db)
        assert record['status']=='ready' and record['sources'][0]['id']=='mine'
        assert record['size_bytes']==len(path.read_bytes())
        # Change source access using a temporary row, never the public layer table.
        from app.models import Layer
        layer=db.get(Layer,'mine');layer.access='CONF';db.flush()
        record=detail('report-0',user=user,db=db)
        assert record['status']=='restricted' and record['sources']==[] and record['size_bytes'] is None
        layer.access='PUB';db.flush()
        path.unlink()
        assert detail('report-0',user=user,db=db)['status']=='missing'
    return ['report archive: pagination, aggregates, Unicode/literal search and inclusive UTC dates',
            'report archive: owner isolation, source ACL, file availability without metadata leaks']


if __name__ == '__main__':
    verify(extra_tables=(Report.__table__,), extra_checks=check_reports)
