"""Run explicitly: python -m app.publish_showcase --owner-email <existing admin>.

Uses the configured database/storage; adds only versioned synthetic public data.
No user accounts, passwords, private uploads or existing layers are changed.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path
from sqlalchemy import select
from . import config
from .db import SessionLocal
from .models import User, Layer, RasterDataset, AnalysisResult
from .services import code, audit
from .storage import save_file
from .sample_data import YEAR, VERSION, NOTE, REGIONS, identifier, workspace, field_layer, ensure_example_farm


def publish(owner_email):
    import numpy as np
    import rasterio
    from rasterio.transform import from_bounds
    pending=[]
    with SessionLocal() as db:
        owner=db.scalar(select(User).where(User.email==owner_email.lower(),User.role=='ADM',User.active.is_(True)))
        if not owner: raise RuntimeError('An existing active administrator is required')
        public,_=workspace(db,owner,'public','DEMO · Ашық деректер / Открытый каталог')
        for region in range(len(REGIONS)): field_layer(db,owner,public.id,region,12,'PUB')
        bounds=[69.84,51.54,69.93,51.60]
        bands={'blue':1,'green':2,'red':3,'nir':4}
        for month,amplitude in [(4,.22),(5,.33),(6,.49),(7,.67),(8,.58),(9,.41)]:
            lid=identifier('public:raster:'+str(month))
            day=f'{YEAR}-{month:02d}-20'
            if not db.get(Layer,lid):
                layer=Layer(id=lid,code=code(db,'LYR-DEMO-RST'),name=f'DEMO · Ақмола · {day}',
                    kind='RST',region='Ақмола',owner_id=owner.id,workspace_id=public.id,access='PUB',demo=True,
                    description=NOTE+' Synthetic reflectance raster, not a satellite observation.',
                    metadata_json={'source':'Synthetic educational reflectance','dataset_version':VERSION,
                        'crs':'EPSG:4326','acquired_at':day,'bounds':bounds,'bands':bands,'scale':1,'width':128,'height':128})
                db.add(layer); db.flush()
                yy,xx=np.mgrid[0:128,0:128]
                ndvi=np.clip(amplitude+.10*np.sin(xx/14)*np.cos(yy/19)-((xx<42)&(yy>65))*.28,-.3,.85)
                red=np.full((128,128),.10,dtype='float32')
                stack=np.stack([red*.5,red*1.8,red,red*(1+ndvi)/(1-ndvi)]).astype('float32')
                stack[:,:2,:]=-9999
                path=config.DATA/'rasters'/f'{lid}.tif'; path.parent.mkdir(exist_ok=True)
                try:
                    with rasterio.open(path,'w',driver='GTiff',width=128,height=128,count=4,dtype='float32',
                        crs='EPSG:4326',transform=from_bounds(*bounds,128,128),nodata=-9999,compress='deflate') as dst:
                        dst.write(stack)
                    db.add(RasterDataset(layer_id=lid,path=save_file(db,path),bands=bands,bounds=bounds,
                        crs='EPSG:4326',scale=1,acquired_at=day))
                except Exception:
                    path.unlink(missing_ok=True); raise
            for index in (['NDVI','EVI','SAVI','NDWI'] if month==9 else ['NDVI']):
                jid=identifier(lid+':'+index)
                job=db.get(AnalysisResult,jid)
                if not job:
                    job=AnalysisResult(id=jid,code=code(db,'ANL-DEMO-'+index),layer_id=lid,owner_id=owner.id,
                        index_name=index,status='queued',parameters={'low_threshold':.2,'anomaly_threshold':.15},
                        created_at=datetime(YEAR,month,20,10))
                    db.add(job)
                if job.status=='queued': pending.append(jid)
                elif job.status!='completed': raise RuntimeError('An existing example analysis needs review: '+job.id)
        farm=ensure_example_farm(db,owner)
        audit(db,owner,'showcase.published',public.id,dataset_version=VERSION)
        db.commit()
    # Compute real outputs from the synthetic inputs using the normal analysis pipeline.
    from .jobs import run_analysis
    for job_id in pending:
        run_analysis(job_id)
        with SessionLocal() as db:
            if db.get(AnalysisResult,job_id).status!='completed':
                raise RuntimeError('Example analysis did not complete: '+job_id)
    return {'public_fields':60,'public_vector_layers':5,'synthetic_rasters':6,'analyses':9,
            'example_workspace_id':farm['id'],'example_fields':12,'seasons':24,'field_work':96}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--owner-email',required=True)
    args=parser.parse_args()
    print(json.dumps(publish(args.owner_email),ensure_ascii=False))
