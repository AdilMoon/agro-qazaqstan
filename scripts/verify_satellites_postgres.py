"""Native PostgreSQL metadata, duplicate lookup and workspace checks; rolled back."""
from pathlib import Path
from sqlalchemy import select
from verify_register_postgres import verify
from app.models import RasterDataset, Counter, AuditLog
from app.satellites import Import, import_key, existing_import, save_import


def check_satellites(db,user):
    body=Import(item_id='S2A_T42UWB_20260930T063319_L2A',bbox=[69.3,51,69.4,51.1],region='Ақмола')
    key=import_key(body)
    item={'properties':{'datetime':'2026-09-30T06:35:00Z','eo:cloud_cover':1},
          'assets':{b:{'raster:bands':[{'scale':.0001,'offset':-.1}]} for b in ['blue','green','red','nir']}}
    info={'bounds':list(body.bbox),'crs':'EPSG:32642','width':400,'height':560,'clear_percent':98.5,'resolution_m':20}
    layer=save_import(db,user,body,item,Path('temporary-unused.tif'),info,key)
    assert existing_import(db,user,key).id==layer.id
    assert layer.demo is False and layer.metadata_json['calibration']['red']['offset']==-.1
    raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer.id))
    assert raster.scale==1 and raster.bands['nir']==4
    user.workspace_id='other'
    assert existing_import(db,user,key) is None
    user.workspace_id='mine'
    assert db.scalar(select(AuditLog).where(AuditLog.action=='satellite.imported')).details['workspace_id']=='mine'
    return ['Sentinel-2 metadata, calibration, reflectance raster and audit persisted',
            'native JSON import-key lookup and workspace duplicate isolation']


if __name__=='__main__':
    verify(extra_tables=tuple(m.__table__ for m in (RasterDataset,Counter,AuditLog)),extra_checks=check_satellites)
