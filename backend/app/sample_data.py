"""Explicit, labelled examples. Never enables demo passwords or copies user data."""
from datetime import date, datetime
from decimal import Decimal, ROUND_DOWN
from uuid import NAMESPACE_URL, uuid5
from sqlalchemy import select, text
from fastapi import HTTPException
from .models import Workspace, Membership, Layer, Feature
from .agronomy_models import CropSeason, FieldWork
from .services import code, audit
from .geo import validate_geojson

YEAR = 2026
VERSION = 'agro-showcase-v1'
NOTE = 'DEMO: синтетикалық оқу деректері / учебные синтетические данные. Не кадастр и не фактическая отчётность.'
REGIONS = [
    ('Ақмола', 69.85, 51.55, 'wheat', 'Бидай'),
    ('Қостанай', 63.70, 52.95, 'barley', 'Арпа'),
    ('Солтүстік Қазақстан', 68.75, 54.00, 'rapeseed', 'Рапс'),
    ('Павлодар', 76.15, 52.35, 'sunflower', 'Күнбағыс'),
    ('Түркістан', 68.40, 43.35, 'cotton', 'Мақта'),
]


def identifier(key):
    return str(uuid5(NAMESPACE_URL, VERSION+':'+key))


def lock_dataset(db, key):
    if db.bind.dialect.name == 'postgresql':
        lock = int(uuid5(NAMESPACE_URL, VERSION+key).int % (2**63-1))
        db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': lock})


def workspace(db, owner, key, name):
    wid = identifier(key)
    lock_dataset(db, key)
    item = db.get(Workspace, wid)
    if item:
        if item.owner_id != owner.id: raise HTTPException(409, 'Example workspace owner mismatch')
        return item, False
    item = Workspace(id=wid, name=name, owner_id=owner.id)
    db.add(item); db.flush()
    db.add(Membership(workspace_id=wid, user_id=owner.id, role='owner'))
    db.flush()
    return item, True


def field_layer(db, owner, workspace_id, region_index, count, access):
    region, x, y, crop, crop_name = REGIONS[region_index]
    lid = identifier(workspace_id+':fields:'+str(region_index))
    existing = db.get(Layer, lid)
    if existing: return list(db.scalars(select(Feature).where(Feature.layer_id == lid).order_by(Feature.id)))
    layer = Layer(id=lid, code=code(db, 'LYR-DEMO-VEC'), name=f'DEMO · {region} · Алқаптар',
                  owner_id=owner.id, workspace_id=workspace_id, region=region, access=access,
                  demo=True, description=NOTE, metadata_json={'source':'Synthetic educational example',
                  'crs':'EPSG:4326', 'acquired_at':f'{YEAR}-09-20', 'dataset_version':VERSION,
                  'lineage':'Generated polygons; not surveyed cadastral boundaries'})
    db.add(layer); db.flush()
    fields=[]
    for i in range(count):
        xx=x+(i%4)*.018; yy=y+(i//4)*.013
        coordinates=[[xx,yy],[xx+.014,yy+.001],[xx+.013,yy+.010],[xx-.001,yy+.009],[xx,yy]]
        props={'name':f'DEMO · {region} · {i+1:02d} алқап','crop':crop_name,'crop_code':crop,
               'land_class':100,'demo':True}
        feature=Feature(id=identifier(lid+':'+str(i)),layer_id=lid,
                        **validate_geojson({'type':'Feature','geometry':{'type':'Polygon','coordinates':[coordinates]},'properties':props})[0])
        db.add(feature); fields.append(feature)
    db.flush()
    return fields


def ensure_example_farm(db, owner):
    """One isolated, editable example per user; retries never overwrite their edits."""
    farm, created = workspace(db, owner, 'farm:'+owner.id, 'DEMO · Оқу шаруашылығы / Учебное хозяйство')
    if created:
        fields=[]
        for region in (0, 1): fields.extend(field_layer(db, owner, farm.id, region, 6, 'INT'))
        for i, field in enumerate(fields):
            for year in (YEAR-1, YEAR):
                area=Decimal(str(field.area_ha)).quantize(Decimal('.001'), rounding=ROUND_DOWN)
                harvested=year<YEAR or i%3==0
                season=CropSeason(code=code(db,'SEA-DEMO'),feature_id=field.id,year=year,
                    crop=field.properties['crop_code'] if year==YEAR else 'barley',variety='DEMO · оқу үлгісі',
                    area_ha=area,sowing_date=date(year,5,18),harvest_date=date(year,9,15) if harvested else None,
                    harvest_t=(area*Decimal('2.4')).quantize(Decimal('.001')) if harvested else None,
                    status='closed' if year<YEAR else 'harvested' if harvested else 'active',
                    notes=NOTE,created_by=owner.id)
                db.add(season); db.flush()
                kinds=[('sowing','Егіс / Посев',5,18,9000),('fertilizing','Қоректендіру / Подкормка',6,12,4200),
                       ('scouting','Алқапты тексеру / Осмотр поля',10 if not harvested else 8,24,700),
                       ('harvesting','Егін жинау / Уборка урожая',10 if not harvested else 9,28 if not harvested else 15,11000)]
                for k,(kind,title,month,day,unit_cost) in enumerate(kinds):
                    finished=harvested or k<2
                    status='completed' if finished else 'in_progress' if k==2 and i%2 else 'planned'
                    planned=date(year,month,day)
                    db.add(FieldWork(code=code(db,'WRK-DEMO'),season_id=season.id,kind=kind,
                        title='DEMO · '+title,planned_date=planned,completed_on=planned if finished else None,
                        status=status,cost_kzt=(area*unit_cost).quantize(Decimal('.01')),
                        quantity=area,unit='ha',notes=NOTE,created_by=owner.id,assignee_id=owner.id))
        audit(db,owner,'example_farm.created',farm.id,dataset_version=VERSION)
        db.flush()
    return {'id':farm.id,'name':farm.name,'role':'owner','personal':False,'created':created,'year':YEAR}
