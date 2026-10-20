"""Idempotent synthetic fixture. Never loaded when DEMO_MODE=false."""
import math
from datetime import datetime
import numpy as np
import rasterio
from rasterio.transform import from_bounds
from sqlalchemy import select
from .config import DATA, DEMO
from .db import SessionLocal
from .models import User,Layer,Feature,RasterDataset,AnalysisResult
from .auth import hash_password
from .services import code,dated
from .geo import validate_geojson
from .jobs import run_analysis

def seed():
    if not DEMO: raise RuntimeError('Demo seeding is disabled')
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email=='analyst@agro.example')): return
        users=[]
        hashed=hash_password('AgroDemo2026!')
        for role,name,email in [('ADM','Әкімші','admin@agro.example'),('ANL','Айдана Серік','analyst@agro.example'),('FRM','Ерлан Омар','farmer@agro.example')]:
            user=User(code=code(db,f'USR-{role}'),name=name,email=email,password_hash=hashed,role=role,verified=True)
            db.add(user); db.flush(); users.append(user)
        analyst=users[1]
        regions=[('Ақмола',69.85,51.55,18,'Бидай'),('Қостанай',63.7,52.95,14,'Арпа'),('Солтүстік Қазақстан',68.75,54.0,12,'Бидай'),('Павлодар',76.15,52.35,9,'Күнбағыс'),('Түркістан',68.4,43.35,7,'Мақта')]
        rng=np.random.default_rng(42)
        for region,x,y,n,crop in regions:
            layer=Layer(code=code(db,dated('LYR-VEC')),name=f'{region} · Егістік алқаптары',region=region,access='PUB',owner_id=analyst.id,demo=True,
                description='Синтетикалық демонстрациялық учаскелер. Нақты кадастрлық шекаралар емес.',metadata_json={'source':'Synthetic demonstration','crs':'EPSG:4326','acquired_at':'2026-09-25','metadata_standard':'ISO 19115 core fields'})
            db.add(layer); db.flush()
            for i in range(n):
                col=i%5; row=i//5; xx=x+col*0.07+rng.uniform(-.005,.005); yy=y+row*.045
                coords=[[xx,yy],[xx+.055,yy+.003],[xx+.05,yy+.035],[xx-.003,yy+.031],[xx,yy]]
                item={'type':'Feature','geometry':{'type':'Polygon','coordinates':[coords]},'properties':{'name':f'{region} · {i+1:02d} алқап','crop':crop,'land_class':100,'demo':True,'ndvi':round(float(rng.uniform(.25,.85)),2)}}
                db.add(Feature(layer_id=layer.id,**validate_geojson(item)[0]))
        pending=[]
        raster_dir=DATA/'rasters'; raster_dir.mkdir(exist_ok=True)
        bounds=[69.82,51.52,70.22,51.76]
        for month,amplitude in [(5,.31),(6,.47),(7,.67),(8,.60),(9,.49)]:
            day=f'2026-{month:02d}-20'
            layer=Layer(code=code(db,dated('LYR-RST')),name=f'Ақмола · {day}',kind='RST',region='Ақмола',access='PUB',owner_id=analyst.id,demo=True,
                description='Synthetic 4-band reflectance raster for testing index calculations. Not satellite observations.',
                metadata_json={'source':'Synthetic 4-band raster','crs':'EPSG:4326','acquired_at':day,'bounds':bounds,'bands':{'blue':1,'green':2,'red':3,'nir':4},'scale':1,'width':256,'height':256})
            db.add(layer); db.flush()
            path=raster_dir/f'{layer.id}.tif'
            yy,xx=np.mgrid[0:256,0:256]; texture=(np.sin(xx/23)+np.cos(yy/29))*.04
            red=np.full((256,256),.15,dtype='float32')+texture*.2
            ndvi=np.clip(amplitude+texture*2-((xx<75)&(yy>150))*.35,-.5,.9)
            nir=red*(1+ndvi)/(1-ndvi)
            stack=np.stack([np.full_like(red,.07),np.full_like(red,.2),red,nir]).astype('float32')
            stack[:,0:4,:]=-9999
            with rasterio.open(path,'w',driver='GTiff',width=256,height=256,count=4,dtype='float32',crs='EPSG:4326',transform=from_bounds(*bounds,256,256),nodata=-9999,tiled=True,compress='deflate') as dst: dst.write(stack)
            db.add(RasterDataset(layer_id=layer.id,path=str(path),bands={'blue':1,'green':2,'red':3,'nir':4},bounds=bounds,crs='EPSG:4326',scale=1,acquired_at=day))
            job=AnalysisResult(code=code(db,dated('ANL-NDVI')),layer_id=layer.id,owner_id=analyst.id,index_name='NDVI',status='queued',parameters={'low_threshold':.2,'anomaly_threshold':.15},created_at=datetime(2026,month,20,10))
            db.add(job); db.flush(); pending.append(job.id)
        db.commit()
    for job_id in pending: run_analysis(job_id)

if __name__=='__main__':
    from .migrate import migrate
    migrate(); seed()
