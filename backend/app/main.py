import io
import json
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta, date
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Depends, HTTPException, Request, Response, UploadFile, File, Form, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func, delete, text, update
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.exc import IntegrityError
from . import config, schemas
from .db import Base, engine, SessionLocal, get_db, now
from .models import User, Session, Verification, Layer, Feature, RasterDataset, AnalysisResult, Report, AuditLog, Anomaly, JobOutbox, IdempotencyKey, PasswordReset
from .auth import optional_user, current_user, roles, rate_limit, digest, hash_password, check_password, create_session, user_json, send_verification
from .services import code, dated, audit, allowed_levels, visible_layers, get_layer, public_layer, layer_visibility
from .geo import validate_geojson, read_shapefile, inspect_raster
from .jobs import dispatch
from .reports import build_report
from .storage import save_file, delete_file, download_file, open_raster
from .auth import registration_policy, can_sign_in

logger=logging.getLogger('agro')
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler=logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(message)s'))
    logger.addHandler(handler)
    logger.propagate=False

@asynccontextmanager
async def lifespan(app):
    from .migrate import migrate
    migrate()
    if config.DEMO:
        from .seed import seed
        seed()
    if not config.REDIS_URL and not config.SERVERLESS:
        # Local process restarts cannot leave jobs permanently running.
        with SessionLocal() as db:
            for job in db.scalars(select(AnalysisResult).where(AnalysisResult.status=='running')):
                job.status='failed'; job.error='Local worker restarted. Retry this analysis.'; job.completed_at=now()
            db.commit()
    if not config.REDIS_URL and not config.SERVERLESS:
        from .queueing import start_local_dispatcher
        stopped, thread = start_local_dispatcher()
    try:
        yield
    finally:
        if not config.REDIS_URL and not config.SERVERLESS:
            stopped.set(); thread.join(timeout=5)

app=FastAPI(title='Agro Qazaqstan API',version='1.5.0',description='Agricultural Web-GIS • EPSG:4326 • RBAC • COG processing',lifespan=lifespan,
    docs_url='/api/docs',openapi_url='/api/openapi.json',redoc_url='/api/redoc')
app.add_middleware(CORSMiddleware,allow_origins=[config.ORIGIN],allow_credentials=True,allow_methods=['GET','POST','PATCH','DELETE'],allow_headers=['Content-Type','X-CSRF-Token','X-Workspace-ID','Idempotency-Key','If-Match'],expose_headers=['X-Request-ID','ETag'])

@app.middleware('http')
async def security_headers(request,call_next):
    import time
    request_id=str(uuid4())
    request.state.request_id=request_id
    started=time.monotonic()
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin=request.headers.get('origin')
        if origin and origin != config.ORIGIN:
            return JSONResponse({'detail':'Origin not allowed'},status_code=403)
    response=await call_next(request)
    response.headers['X-Request-ID']=request_id
    logger.info(json.dumps({'event':'http.request','request_id':request_id,'method':request.method,'path':request.url.path,'status':response.status_code,'duration_ms':round((time.monotonic()-started)*1000,2)}))
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='strict-origin-when-cross-origin'
    response.headers['Cache-Control']='no-store'
    if config.PRODUCTION: response.headers['Strict-Transport-Security']='max-age=31536000; includeSubDomains'
    return response

@app.exception_handler(IntegrityError)
async def integrity_error(request,exc):
    return JSONResponse({'detail':'This record conflicts with existing data'},status_code=409)

@app.get('/api/health',tags=['System'])
def health(db:DBSession=Depends(get_db)):
    db.execute(text('SELECT 1'))
    return {'status':'ok','database':'postgresql/postgis' if engine.dialect.name=='postgresql' else 'sqlite (local development)',
        'queue':'request-scoped' if config.SERVERLESS else 'celery/redis' if config.REDIS_URL else 'local executor','demo':config.DEMO,
        'limits':{'upload_bytes':config.MAX_UPLOAD,'cloud_file_bytes':config.CLOUD_STORAGE_BYTES if config.SERVERLESS else None}}

@app.post('/api/auth/register',status_code=201,tags=['Authentication'])
def register(body:schemas.Register,request:Request,response:Response,db:DBSession=Depends(get_db)):
    rate_limit(f'register:{request.client.host}',5,300)
    if not registration_policy()['registration']:
        raise HTTPException(503,'Registration is currently unavailable')
    email=body.email.lower()
    if email.endswith('@agro.example'):
        raise HTTPException(422,'Demo accounts are available only in local development')
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,'Email already registered')
    if config.SERVERLESS: rate_limit('register:global',100,86400)
    verification_required=config.REGISTRATION_MODE=='email'
    user=User(code=code(db,'USR-FRM'),name=body.name,email=email,password_hash=hash_password(body.password),role='FRM',email_verification_required=verification_required)
    db.add(user); db.flush()
    if not verification_required:
        csrf=create_session(db,user,response)
        audit(db,user,'auth.register',user.code,verification_required=False); db.commit()
        return {'status':'signed_in','user':user_json(user),'csrf':csrf}
    token=secrets.token_urlsafe(40)
    db.add(Verification(token_hash=digest(token),user_id=user.id,expires_at=now()+timedelta(hours=24)))
    try: send_verification(user,token)
    except Exception:
        db.rollback(); logger.exception('Verification delivery failed'); raise HTTPException(503,'Email delivery unavailable; please retry later')
    audit(db,user,'auth.register',user.code); db.commit()
    return {'status':'verification_required','message':'Verification email sent.'}

@app.post('/api/auth/verify',tags=['Authentication'])
def verify(body:schemas.Verify,request:Request,db:DBSession=Depends(get_db)):
    rate_limit(f'verify:{request.client.host}',10,60)
    user_id=db.execute(delete(Verification).where(Verification.token_hash==digest(body.token),Verification.expires_at>=now()).returning(Verification.user_id)).scalar_one_or_none()
    if not user_id: raise HTTPException(400,'Invalid or expired verification link')
    user=db.get(User,user_id); user.verified=True
    audit(db,user,'auth.verified',user.code); db.commit()
    return {'message':'Email verified. You can sign in.'}

@app.post('/api/auth/login',tags=['Authentication'])
def login(body:schemas.Login,request:Request,response:Response,db:DBSession=Depends(get_db)):
    rate_limit(f'login:{request.client.host}',15,60)
    user=db.scalar(select(User).where(User.email==body.email.lower()))
    # Always run bcrypt to avoid an obvious account-existence timing side channel.
    fallback='$2b$12$R9h/cIPz0gi.URNNX3kh2OPST9/PgBkqquzi.Ss7KIUgO2t0jWMUW'
    valid=check_password(body.password,user.password_hash if user else fallback)
    if not user or not valid or not user.active:
        audit(db,None,'auth.login_failed'); db.commit(); raise HTTPException(401,'Invalid email or password')
    if not can_sign_in(user): raise HTTPException(403,'Verify your email first')
    csrf=create_session(db,user,response); audit(db,user,'auth.login',user.code); db.commit()
    return {'user':user_json(user),'csrf':csrf}

@app.get('/api/auth/me',tags=['Authentication'])
def me(request:Request,user=Depends(optional_user)):
    return {'user':user_json(user) if user else None,'csrf':request.state.session.csrf if user else None,'demo':config.DEMO,'runtime':{'cloud':config.SERVERLESS,'upload_mb':config.MAX_UPLOAD//(1024*1024),**registration_policy()}}

@app.post('/api/auth/logout',tags=['Authentication'])
def logout(request:Request,response:Response,user=Depends(current_user),db:DBSession=Depends(get_db)):
    db.delete(db.get(Session,request.state.session.token_hash)); audit(db,user,'auth.logout',user.code); db.commit()
    response.delete_cookie('agro_session',path='/'); return {'ok':True}

@app.patch('/api/profile',tags=['Users'])
def profile(body:schemas.ProfileUpdate,user=Depends(current_user),db:DBSession=Depends(get_db)):
    user.name=body.name; audit(db,user,'profile.update',user.code); db.commit(); return user_json(user)

@app.post('/api/profile/password',tags=['Users'])
def change_password(body:schemas.PasswordUpdate,response:Response,user=Depends(current_user),db:DBSession=Depends(get_db)):
    if not check_password(body.current_password,user.password_hash): raise HTTPException(400,'Current password is incorrect')
    user.password_hash=hash_password(body.new_password)
    db.execute(delete(PasswordReset).where(PasswordReset.user_id==user.id))
    db.execute(delete(Session).where(Session.user_id==user.id)); audit(db,user,'auth.password_changed',user.code); db.commit()
    response.delete_cookie('agro_session',path='/'); return {'ok':True}

@app.get('/api/layers',tags=['Layers'])
def layers(q:str='',kind:str='',offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=200),user=Depends(optional_user),db:DBSession=Depends(get_db)):
    statement=visible_layers(user)
    if q: statement=statement.where(Layer.name.ilike(f'%{q[:150]}%'))
    if kind: statement=statement.where(Layer.kind==kind)
    total=db.scalar(select(func.count()).select_from(statement.subquery()))
    records=db.scalars(statement.order_by(Layer.created_at.desc()).offset(offset).limit(limit)).all()
    counts={row[0]:(row[1],row[2]) for row in db.execute(select(Feature.layer_id,func.count(),func.sum(Feature.area_ha)).where(Feature.layer_id.in_([l.id for l in records])).group_by(Feature.layer_id))}
    return {'items':[public_layer(l,*counts.get(l.id,(0,0))) for l in records],'total':total}

def add_vector(db,user,body,features):
    from .tenancy import require_editor
    require_editor(user)
    if body.access not in allowed_levels(user): raise HTTPException(403,'Cannot assign this confidentiality level')
    layer=Layer(code=code(db,dated('LYR-VEC')),name=body.name,owner_id=user.id,workspace_id=user.workspace_id,description=body.description,region=body.region,access=body.access,
        metadata_json={'source':body.source,'crs':'EPSG:4326','acquired_at':str(body.acquired_at or date.today()),'language':'kaz','metadata_standard':'ISO 19115 core fields','lineage':'User-provided vector data'})
    db.add(layer); db.flush()
    for item in features: db.add(Feature(layer_id=layer.id,**item))
    audit(db,user,'layer.created',layer.code,features=len(features)); db.commit(); return public_layer(layer,len(features),sum(f['area_ha'] for f in features))

@app.post('/api/layers',status_code=201,tags=['Layers'])
def create_layer(body:schemas.LayerCreate,user=Depends(roles('ADM','ANL','FRM')),db:DBSession=Depends(get_db)):
    return add_vector(db,user,body,validate_geojson(body.geojson))

@app.post('/api/layers/upload',status_code=201,tags=['Layers'])
async def upload_layer(file:UploadFile=File(...),name:str=Form(...,min_length=2,max_length=150),access:schemas.Access=Form('INT'),
    region:str=Form('Қазақстан',max_length=100),description:str=Form('',max_length=3000),source:str=Form('User upload',max_length=300),
    acquired_at:date=Form(...),bands:str=Form('{"blue":1,"green":2,"red":3,"nir":4}'),scale:float=Form(1.0),
    user=Depends(roles('ADM','ANL','FRM')),db:DBSession=Depends(get_db)):
    from .tenancy import require_editor
    require_editor(user)
    if access not in allowed_levels(user): raise HTTPException(403,'Cannot assign this confidentiality level')
    content=await file.read(config.MAX_UPLOAD+1)
    if len(content)>config.MAX_UPLOAD: raise HTTPException(413,f'Maximum file size is {config.MAX_UPLOAD//(1024*1024)} MB')
    suffix=Path(file.filename or '').suffix.lower()
    if suffix in ('.json','.geojson','.zip'):
        try: document=read_shapefile(content) if suffix=='.zip' else json.loads(content)
        except (ValueError,UnicodeDecodeError): raise HTTPException(422,'Invalid GeoJSON encoding')
        body=schemas.LayerCreate(name=name,description=description,region=region,access=access,geojson=document,source=source,acquired_at=acquired_at)
        return add_vector(db,user,body,validate_geojson(document))
    if suffix not in ('.tif','.tiff'): raise HTTPException(422,'Supported formats: GeoJSON, Shapefile ZIP, GeoTIFF')
    path=config.DATA/'rasters'/f'{uuid4()}.tif'; path.parent.mkdir(exist_ok=True); path.write_bytes(content)
    try:
        try: band_map=json.loads(bands)
        except ValueError: raise HTTPException(422,'Invalid band mapping JSON')
        info=inspect_raster(path,band_map,scale)
        layer=Layer(code=code(db,dated('LYR-RST')),name=name,owner_id=user.id,workspace_id=user.workspace_id,kind='RST',access=access,description=description,region=region,
            metadata_json={'source':source,'acquired_at':str(acquired_at),'crs':info['crs'],'bounds':info['bounds'],'bands':band_map,'scale':scale,'width':info['width'],'height':info['height'],'metadata_standard':'ISO 19115 core fields'})
        db.add(layer); db.flush()
        db.add(RasterDataset(layer_id=layer.id,path=save_file(db,path),bands=band_map,bounds=info['bounds'],crs=info['crs'],scale=scale,acquired_at=str(acquired_at)))
        audit(db,user,'raster.uploaded',layer.code); db.commit(); return public_layer(layer)
    except Exception:
        path.unlink(missing_ok=True); raise

@app.get('/api/layers/{layer_id}',tags=['Layers'])
def layer_detail(layer_id:str,response:Response,user=Depends(optional_user),db:DBSession=Depends(get_db)):
    layer=get_layer(db,layer_id,user)
    response.headers['ETag']=f'"{layer.revision}"'
    return public_layer(layer)

@app.patch('/api/layers/{layer_id}',tags=['Layers'])
def update_layer(layer_id:str,body:schemas.LayerUpdate,request:Request,user=Depends(current_user),db:DBSession=Depends(get_db)):
    layer=get_layer(db,layer_id,user,True)
    if body.access not in allowed_levels(user): raise HTTPException(403,'Cannot assign this confidentiality level')
    expected=request.headers.get('If-Match')
    if expected is not None and expected != f'"{layer.revision}"':
        raise HTTPException(412,'Layer changed; reload before saving')
    revision=layer.revision
    changed=db.execute(update(Layer).where(Layer.id==layer.id,Layer.revision==revision).values(
        name=body.name,description=body.description,access=body.access,revision=revision+1))
    if changed.rowcount!=1: raise HTTPException(409,'Concurrent update; reload before saving')
    db.refresh(layer)
    audit(db,user,'layer.updated',layer.code); db.commit(); return public_layer(layer)

@app.delete('/api/layers/{layer_id}',tags=['Layers'])
def delete_layer(layer_id:str,user=Depends(current_user),db:DBSession=Depends(get_db)):
    layer=get_layer(db,layer_id,user,True)
    if db.scalar(select(AnalysisResult.id).where(AnalysisResult.layer_id==layer_id).limit(1)):
        raise HTTPException(409,'This layer has analysis history; preserve it for traceability')
    from .agronomy_models import CropSeason
    if db.scalar(select(CropSeason.id).join(Feature).where(Feature.layer_id==layer_id).limit(1)):
        raise HTTPException(409,'This layer has agronomic history; preserve it for traceability')
    raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer_id))
    path=raster.path if raster else None
    audit(db,user,'layer.deleted',layer.code); db.delete(layer)
    if path and path.startswith('dbfile:'): delete_file(db,path)
    db.commit()
    if path and not path.startswith('dbfile:'): delete_file(db,path)
    return {'ok':True}

@app.get('/api/layers/{layer_id}/features',tags=['Map'])
def features(layer_id:str,bbox:str|None=None,user=Depends(optional_user),db:DBSession=Depends(get_db)):
    get_layer(db,layer_id,user)
    from .spatial import feature_page, collection
    records,_=feature_page(db,layer_id,bbox,0,10000)
    return collection(records,layer_id)

@app.get('/api/layers/{layer_id}/feature-page',tags=['Map'])
def paged_features(layer_id:str,bbox:str|None=None,offset:int=Query(0,ge=0),limit:int=Query(1000,ge=1,le=2000),user=Depends(optional_user),db:DBSession=Depends(get_db)):
    from .spatial import feature_page, collection
    get_layer(db,layer_id,user)
    records,total=feature_page(db,layer_id,bbox,offset,limit)
    return {**collection(records,layer_id),'total':total,'offset':offset,'limit':limit,'next_offset':offset+limit if offset+limit<total else None}

@app.get('/api/layers/{layer_id}/export',tags=['Layers'])
def export_layer(layer_id:str,user=Depends(optional_user),db:DBSession=Depends(get_db)):
    layer=get_layer(db,layer_id,user)
    if layer.kind=='RST':
        raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer_id))
        return download_file(raster.path,media_type='image/tiff',filename=f'{layer.code}.tif')
    result=features(layer_id,None,user,db)
    return Response(json.dumps(result,ensure_ascii=False),media_type='application/geo+json',headers={'Content-Disposition':f'attachment; filename="{layer.code}.geojson"'})

def analysis_json(job):
    return dict(id=job.id,code=job.code,layer_id=job.layer_id,owner_id=job.owner_id,index=job.index_name,status=job.status,progress=job.progress,
        statistics=job.statistics,parameters=job.parameters,error=job.error,created_at=job.created_at.isoformat(),completed_at=job.completed_at.isoformat() if job.completed_at else None)

@app.post('/api/analyses',status_code=202,tags=['Analysis'])
def analyze(body:schemas.Analyze,request:Request,user=Depends(roles('ADM','ANL')),db:DBSession=Depends(get_db)):
    import hashlib
    from .tenancy import require_editor
    require_editor(user)
    layer=get_layer(db,body.layer_id,user)
    key=request.headers.get('Idempotency-Key')
    payload_hash=hashlib.sha256(json.dumps(body.model_dump(),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if key is not None:
        if not 8<=len(key)<=128 or not key.isascii() or not all(c.isalnum() or c in '-_.' for c in key):
            raise HTTPException(422,'Idempotency-Key must be 8–128 ASCII letters, digits, dots, hyphens or underscores')
        existing=db.get(IdempotencyKey,(user.id,key))
        if existing:
            if existing.payload_hash!=payload_hash: raise HTTPException(409,'Idempotency key already used with another request')
            return analysis_json(db.get(AnalysisResult,existing.job_id))
    if layer.kind!='RST': raise HTTPException(422,'Select a raster layer')
    raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer.id))
    required={'NDVI':{'nir','red'},'EVI':{'nir','red','blue'},'SAVI':{'nir','red'},'NDWI':{'green','nir'}}[body.index]
    if not raster or not required.issubset(raster.bands): raise HTTPException(422,f'Required bands: {sorted(required)}')
    if body.aoi:
        from shapely.geometry import shape,box
        if shape(body.aoi).intersection(box(*raster.bounds)).area<=0:
            raise HTTPException(422,'AOI does not intersect the raster extent')
    if body.baseline_id:
        baseline=db.get(AnalysisResult,body.baseline_id)
        if not baseline or baseline.status!='completed' or baseline.index_name!=body.index: raise HTTPException(422,'Baseline must be a completed result with the same index')
        get_layer(db,baseline.layer_id,user)
        if json.dumps(baseline.parameters.get('aoi'),sort_keys=True)!=json.dumps(body.aoi,sort_keys=True) or baseline.parameters.get('all_touched',False)!=body.all_touched:
            raise HTTPException(422,'Baseline must use the same AOI and pixel inclusion rule')
        base_raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==baseline.layer_id))
        if not base_raster or any(abs(a-b)>0.0001 for a,b in zip(raster.bounds,base_raster.bounds)):
            raise HTTPException(422,'Baseline must cover the same extent')
    rate_limit(f'analysis:{user.id}',10,60)
    job=AnalysisResult(code=code(db,dated(f'ANL-{body.index}')),layer_id=layer.id,owner_id=user.id,index_name=body.index,
        parameters=body.model_dump(exclude={'layer_id','index'}))
    db.add(job); db.flush()
    db.add(JobOutbox(job_id=job.id))
    if key: db.add(IdempotencyKey(user_id=user.id,key=key,payload_hash=payload_hash,job_id=job.id))
    audit(db,user,'analysis.queued',job.code)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        existing=db.get(IdempotencyKey,(user.id,key)) if key else None
        if not existing: raise
        if existing.payload_hash!=payload_hash: raise HTTPException(409,'Idempotency key already used with another request')
        return analysis_json(db.get(AnalysisResult,existing.job_id))
    try: dispatch(job.id)
    except Exception: logger.exception('Immediate dispatch failed; durable outbox will retry')
    if config.SERVERLESS: db.refresh(job)
    return analysis_json(job)

@app.get('/api/analyses',tags=['Analysis'])
def analyses(layer_id:str='',limit:int=Query(100,ge=1,le=300),user=Depends(optional_user),db:DBSession=Depends(get_db)):
    if config.SERVERLESS:
        from .jobs import recover_stale_jobs
        recover_stale_jobs()
    statement=select(AnalysisResult).join(Layer).where(layer_visibility(user))
    if layer_id: statement=statement.where(AnalysisResult.layer_id==layer_id)
    return [analysis_json(a) for a in db.scalars(statement.order_by(AnalysisResult.created_at.desc()).limit(limit))]

@app.get('/api/analyses/{job_id}',tags=['Analysis'])
def analysis_detail(job_id:str,user=Depends(optional_user),db:DBSession=Depends(get_db)):
    if config.SERVERLESS:
        from .jobs import recover_stale_jobs
        recover_stale_jobs()
    job=db.get(AnalysisResult,job_id)
    if not job: raise HTTPException(404,'Analysis not found')
    get_layer(db,job.layer_id,user); return analysis_json(job)

def completed_job(db,job_id,user):
    job=db.get(AnalysisResult,job_id)
    if not job: raise HTTPException(404,'Analysis not found')
    get_layer(db,job.layer_id,user)
    if job.status!='completed' or not job.output_path: raise HTTPException(409,'Output is not ready')
    return job

@app.get('/api/analyses/{job_id}/download',tags=['Analysis'])
def download_analysis(job_id:str,user=Depends(optional_user),db:DBSession=Depends(get_db)):
    job=completed_job(db,job_id,user)
    return download_file(job.output_path,media_type='image/tiff',filename=f'{job.code}.tif')

@app.get('/api/analyses/{job_id}/preview.png',tags=['Map'])
def preview_analysis(job_id:str,user=Depends(optional_user),db:DBSession=Depends(get_db)):
    import numpy as np
    import rasterio
    from rasterio.vrt import WarpedVRT
    from rasterio.enums import Resampling
    from PIL import Image
    job=completed_job(db,job_id,user)
    with open_raster(job.output_path) as src:
        with WarpedVRT(src,crs='EPSG:3857') as vrt:
            data=vrt.read(1,out_shape=(512,512),masked=True,resampling=Resampling.bilinear)
    normalized=np.clip((data.filled(-1)+1)/2,0,1)
    stops=np.array([[128,41,31],[232,150,55],[241,213,95],[135,184,75],[19,112,69]],dtype=float)
    rgb=np.stack([np.interp(normalized,np.linspace(0,1,5),stops[:,i]) for i in range(3)],axis=-1).astype('uint8')
    alpha=np.where(np.ma.getmaskarray(data),0,220).astype('uint8')
    image=Image.fromarray(np.dstack([rgb,alpha])); buffer=io.BytesIO(); image.save(buffer,format='PNG')
    return Response(buffer.getvalue(),media_type='image/png')

@app.get('/api/anomalies',tags=['Analysis'])
def anomalies(user=Depends(optional_user),db:DBSession=Depends(get_db)):
    rows=db.execute(select(Anomaly,Layer.name,Layer.id,Layer.demo).join(AnalysisResult,Anomaly.analysis_id==AnalysisResult.id).join(Layer,AnalysisResult.layer_id==Layer.id).where(layer_visibility(user)).order_by(Anomaly.created_at.desc()).limit(100)).all()
    return [dict(id=a.id,code=a.code,severity=a.severity,message=a.message,acknowledged=a.acknowledged,layer=name,layer_id=lid,demo=demo,created_at=a.created_at.isoformat()) for a,name,lid,demo in rows]

@app.patch('/api/anomalies/{anomaly_id}/acknowledge',tags=['Analysis'])
def acknowledge(anomaly_id:str,user=Depends(roles('ADM','ANL','FRM')),db:DBSession=Depends(get_db)):
    anomaly=db.get(Anomaly,anomaly_id)
    if not anomaly: raise HTTPException(404,'Anomaly not found')
    job=db.get(AnalysisResult,anomaly.analysis_id); get_layer(db,job.layer_id,user,True)
    anomaly.acknowledged=True; audit(db,user,'anomaly.acknowledged',anomaly.code); db.commit(); return {'ok':True}

@app.get('/api/dashboard',tags=['Dashboard'])
def dashboard(user=Depends(optional_user),db:DBSession=Depends(get_db)):
    layer_ids=list(db.scalars(visible_layers(user).with_only_columns(Layer.id)))
    count,area=db.execute(select(func.count(Feature.id),func.coalesce(func.sum(Feature.area_ha),0)).where(Feature.layer_id.in_(layer_ids))).one()
    jobs=db.scalars(select(AnalysisResult).where(AnalysisResult.layer_id.in_(layer_ids),AnalysisResult.status=='completed').order_by(AnalysisResult.created_at)).all()
    rasters={r.layer_id:r for r in db.scalars(select(RasterDataset).where(RasterDataset.layer_id.in_(layer_ids)))}
    latest={}
    for job in jobs:
        if job.index_name=='NDVI' and not job.parameters.get('aoi'):
            extent=tuple(rasters[job.layer_id].bounds)
            previous=latest.get(extent)
            if previous is None or (rasters[job.layer_id].acquired_at,job.created_at)>(rasters[previous.layer_id].acquired_at,previous.created_at): latest[extent]=job
    weights=sum(j.statistics.get('valid_pixels',0) for j in latest.values())
    mean=sum(j.statistics.get('mean',0)*j.statistics.get('valid_pixels',0) for j in latest.values())/weights if weights else None
    regions=db.execute(select(Layer.region,func.sum(Feature.area_ha),func.count(Feature.id)).join(Feature).where(Layer.id.in_(layer_ids)).group_by(Layer.region)).all()
    return {'layers':len(layer_ids),'features':count,'area_ha':round(area,1),'ndvi':round(mean,3) if mean is not None else None,
        'anomalies':db.scalar(select(func.count()).select_from(Anomaly).join(AnalysisResult).where(AnalysisResult.layer_id.in_(layer_ids),Anomaly.acknowledged.is_(False))),
        'series':[{'date':j.statistics.get('acquired_at',j.created_at.date().isoformat()),'index':j.index_name,'value':j.statistics.get('mean'),'layer_id':j.layer_id,'demo':j.statistics.get('demo',False),'extent':rasters[j.layer_id].bounds,'scope':'aoi' if j.parameters.get('aoi') else 'full_raster'} for j in jobs],
        'regions':[{'name':r,'area_ha':round(a,1),'features':c} for r,a,c in regions], 'demo':config.DEMO,
        'has_demo':bool(db.scalar(select(func.count()).select_from(Layer).where(Layer.id.in_(layer_ids),Layer.demo.is_(True))))}

@app.post('/api/reports',status_code=201,tags=['Reports'])
def create_report(body:schemas.ReportCreate,user=Depends(roles('ADM','ANL','FRM')),db:DBSession=Depends(get_db)):
    layers=[get_layer(db,lid,user) for lid in dict.fromkeys(body.layer_ids)]
    report=Report(id=str(uuid4()),code=code(db,dated('RPT')),title=body.title,owner_id=user.id,format=body.format,path='',parameters={'layer_ids':[l.id for l in layers]})
    try: report.path=save_file(db,build_report(db,report,layers))
    except HTTPException: raise
    except Exception:
        logger.exception('Report generation failed'); raise HTTPException(500,'Report generation failed')
    db.add(report); audit(db,user,'report.created',report.code); db.commit()
    return {'id':report.id,'code':report.code,'title':report.title,'format':report.format,'created_at':report.created_at.isoformat()}

@app.get('/api/reports',tags=['Reports'])
def reports(user=Depends(current_user),db:DBSession=Depends(get_db)):
    statement=select(Report)
    if user.role!='ADM': statement=statement.where(Report.owner_id==user.id)
    return [{'id':r.id,'code':r.code,'title':r.title,'format':r.format,'created_at':r.created_at.isoformat()} for r in db.scalars(statement.order_by(Report.created_at.desc()).limit(100))]

@app.get('/api/reports/{report_id}/download',tags=['Reports'])
def download_report(report_id:str,user=Depends(current_user),db:DBSession=Depends(get_db)):
    from .report_center import report_access, source_ids, file_size
    report=report_access(db,report_id,user)
    for lid in source_ids(report): get_layer(db,lid,user)
    if file_size(report) is None: raise HTTPException(410,'Report file is unavailable. Create a new report.')
    return download_file(report.path,filename=f'{report.code}.{report.format}',media_type='application/pdf' if report.format=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@app.get('/api/users',tags=['Administration'])
def users(q:str=Query('',max_length=150),offset:int=Query(0,ge=0),limit:int=Query(200,ge=1,le=200),user=Depends(roles('ADM')),db:DBSession=Depends(get_db)):
    statement=select(User).where(User.deleted_at.is_(None))
    if q.strip():
        from sqlalchemy import or_
        pattern='%'+q.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        statement=statement.where(or_(User.name.ilike(pattern,escape='\\'),User.email.ilike(pattern,escape='\\'),User.code.ilike(pattern,escape='\\')))
    return [user_json(u) for u in db.scalars(statement.order_by(User.created_at.desc(),User.id).offset(offset).limit(limit))]

@app.patch('/api/users/{user_id}',tags=['Administration'])
def update_user(user_id:str,body:schemas.UserUpdate,user=Depends(roles('ADM')),db:DBSession=Depends(get_db)):
    target=db.scalar(select(User).where(User.id==user_id,User.deleted_at.is_(None)).with_for_update())
    if not target: raise HTTPException(404,'User not found')
    if target.id==user.id: raise HTTPException(400,'You cannot change your own administrator role or active status')
    # User code is immutable even after a role change.
    target.role=body.role; target.active=body.active
    db.execute(delete(Session).where(Session.user_id==target.id))
    audit(db,user,'user.updated',target.code,role=body.role,active=body.active); db.commit(); return user_json(target)

@app.get('/api/audit',tags=['Administration'])
def logs(offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=200),user=Depends(roles('ADM')),db:DBSession=Depends(get_db)):
    return [dict(id=a.id,actor_id=a.actor_id,action=a.action,object_code=a.object_code,details=a.details,created_at=a.created_at.isoformat()) for a in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).offset(offset).limit(limit))]

@app.get('/api/geocode',tags=['Map'])
def geocode(q:str=Query(...,min_length=2,max_length=100),user=Depends(optional_user),db:DBSession=Depends(get_db)):
    from shapely.geometry import shape
    # Offline regional gazetteer plus names of accessible features; no user data leaves the server.
    places=[('Астана · Astana',71.43,51.13),('Алматы · Almaty',76.89,43.24),('Шымкент · Shymkent',69.59,42.32),('Қостанай · Костанай · Kostanay',63.62,53.22),('Көкшетау · Кокшетау · Kokshetau',69.4,53.28),('Петропавл · Petropavl',69.15,54.87),('Түркістан · Туркестан · Turkistan',68.25,43.30),('Қарағанды · Караганда · Karaganda',73.10,49.80),('Павлодар · Pavlodar',76.97,52.28)]
    result=[{'name':n,'center':[x,y],'source':'regional gazetteer'} for n,x,y in places if q.lower() in n.lower()]
    features=db.scalars(select(Feature).join(Layer).where(layer_visibility(user)).limit(10000))
    for f in features:
        name=str(f.properties.get('name',''))
        if q.lower() in name.lower():
            c=shape(f.geometry).centroid; result.append({'name':name,'center':[c.x,c.y],'source':'catalog'})
        if len(result)>=20: break
    return result

@app.post('/api/layers/{layer_id}/publish',tags=['Administration'])
def publish_layer(layer_id:str,user=Depends(roles('ADM')),db:DBSession=Depends(get_db)):
    from .geoserver import publish
    layer=get_layer(db,layer_id,user)
    try: result=publish(layer)
    except HTTPException: raise
    except Exception:
        logger.exception('GeoServer publishing failed'); raise HTTPException(502,'GeoServer is unavailable or rejected the layer')
    layer.metadata_json={**layer.metadata_json,'geoserver':result['wms_layer']}
    audit(db,user,'layer.published',layer.code); db.commit(); return result

from .workspaces import router as workspace_router
app.include_router(workspace_router)

@app.post('/api/analyses/{job_id}/cancel',tags=['Analysis'])
def cancel_analysis(job_id:str,user=Depends(roles('ADM','ANL')),db:DBSession=Depends(get_db)):
    job=db.get(AnalysisResult,job_id)
    if not job: raise HTTPException(404,'Analysis not found')
    get_layer(db,job.layer_id,user)
    if job.owner_id!=user.id and user.role!='ADM': raise HTTPException(403,'Only the job owner can cancel it')
    if job.status=='cancelled': return analysis_json(job)
    changed=db.execute(update(AnalysisResult).where(AnalysisResult.id==job_id,AnalysisResult.status.in_(['queued','running'])).values(status='cancelled',completed_at=now()))
    if not changed.rowcount: raise HTTPException(409,'Only queued or running analyses can be cancelled')
    db.execute(delete(JobOutbox).where(JobOutbox.job_id==job_id))
    audit(db,user,'analysis.cancelled',job.code); db.commit(); db.refresh(job)
    return analysis_json(job)

@app.post('/api/analyses/{job_id}/retry',status_code=202,tags=['Analysis'])
def retry_analysis(job_id:str,request:Request,user=Depends(roles('ADM','ANL')),db:DBSession=Depends(get_db)):
    job=db.get(AnalysisResult,job_id)
    if not job: raise HTTPException(404,'Analysis not found')
    get_layer(db,job.layer_id,user)
    if job.owner_id!=user.id and user.role!='ADM': raise HTTPException(403,'Only the job owner can retry it')
    if job.status not in ('failed','cancelled'): raise HTTPException(409,'Retry requires a failed or cancelled analysis')
    body=schemas.Analyze(layer_id=job.layer_id,index=job.index_name,**job.parameters)
    return analyze(body,request,user,db)

from .operations import router as operations_router
from .tiles import router as tiles_router
app.include_router(operations_router)
app.include_router(tiles_router)

from .recovery import router as recovery_router
app.include_router(recovery_router)

from .agronomy import router as agronomy_router
from .monitoring import router as monitoring_router
app.include_router(agronomy_router)
app.include_router(monitoring_router)

from .field_register import router as field_register_router
app.include_router(field_register_router)

from .calendar import router as calendar_router
app.include_router(calendar_router)

from .field_activity import router as field_activity_router
app.include_router(field_activity_router)

from .work_planning import router as work_planning_router
app.include_router(work_planning_router)

from .report_center import router as report_center_router
app.include_router(report_center_router)

from .monitor_cases import router as monitor_cases_router
app.include_router(monitor_cases_router)

from .satellites import router as satellites_router
app.include_router(satellites_router)

from .user_moderation import router as user_moderation_router
app.include_router(user_moderation_router)
