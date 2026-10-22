"""Durable database job state; Celery/Redis in deployment, thread executor locally."""
import logging
import time
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import timedelta
import numpy as np
import rasterio
from rasterio.shutil import copy as raster_copy
from sqlalchemy import select, update, delete
from .config import DATA, REDIS_URL, SERVERLESS
from .storage import open_raster, save_file
from .db import SessionLocal, now
from .models import AnalysisResult, RasterDataset, Anomaly, Layer, JobOutbox
from .services import code, dated, audit
from .geo import spectral_index

log = logging.getLogger(__name__)
executor = ThreadPoolExecutor(max_workers=2)

class JobCancelled(Exception): pass

def run_analysis(job_id):
    started = time.monotonic()
    with SessionLocal() as db:
        # A compare-and-swap prevents duplicate Celery deliveries from processing concurrently.
        claim=db.execute(update(AnalysisResult).where(AnalysisResult.id==job_id, AnalysisResult.status=='queued').values(status='running',progress=5,heartbeat_at=now()))
        if claim.rowcount: db.execute(delete(JobOutbox).where(JobOutbox.job_id==job_id))
        db.commit()
        if not claim.rowcount: return
        job=db.get(AnalysisResult,job_id)
        work_path=DATA/'results'/f'{job.id}.work.tif'
        output_path=DATA/'results'/f'{job.id}.tif'
        work_path.parent.mkdir(exist_ok=True)
        try:
            raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==job.layer_id))
            if not raster: raise ValueError('This layer has no raster dataset')
            histogram=np.zeros(20,dtype=np.int64)
            count=low=0
            total=total_sq=0.0
            minimum,maximum=float('inf'),float('-inf')
            classes={'low':0,'moderate':0,'healthy':0}
            with open_raster(raster.path) as source:
                if SERVERLESS and source.width*source.height > 2_000_000:
                    raise ValueError('Free cloud analysis is limited to two million pixels')
                aoi=None
                if job.parameters.get('aoi'):
                    from rasterio.warp import transform_geom
                    aoi=transform_geom('EPSG:4326',source.crs,job.parameters['aoi'])
                profile=source.profile.copy()
                profile.update(driver='GTiff',count=1,dtype='float32',nodata=-9999.0,compress='deflate',tiled=True,blockxsize=256,blockysize=256)
                with rasterio.open(work_path,'w',**profile) as destination:
                    windows=list(destination.block_windows(1))
                    for i,(_,window) in enumerate(windows):
                        if SERVERLESS and time.monotonic()-started > 200:
                            raise TimeoutError('Free cloud processing deadline exceeded')
                        bands={key:source.read(band,window=window,masked=True).astype('float32').filled(np.nan)*raster.scale for key,band in raster.bands.items()}
                        result=spectral_index(job.index_name,bands)
                        if aoi:
                            from rasterio.features import geometry_mask
                            inside=geometry_mask([aoi],out_shape=result.shape,transform=source.window_transform(window),invert=True,all_touched=job.parameters.get('all_touched',False))
                            result=np.where(inside,result,np.nan)
                        valid=result[np.isfinite(result)].astype('float64')
                        if valid.size:
                            count+=valid.size; total+=float(valid.sum()); total_sq+=float((valid**2).sum())
                            minimum=min(minimum,float(valid.min())); maximum=max(maximum,float(valid.max()))
                            low+=int((valid<job.parameters['low_threshold']).sum())
                            classes['low']+=int((valid<0.2).sum()); classes['moderate']+=int(((valid>=0.2)&(valid<0.5)).sum()); classes['healthy']+=int((valid>=0.5).sum())
                            histogram+=np.histogram(valid,bins=20,range=(-1,1))[0]
                        destination.write(np.where(np.isfinite(result),result,-9999).astype('float32'),1,window=window)
                        if i%20==0:
                            changed=db.execute(update(AnalysisResult).where(AnalysisResult.id==job_id,AnalysisResult.status=='running').values(progress=5+int(80*(i+1)/len(windows)),heartbeat_at=now()))
                            db.commit()
                            if not changed.rowcount: raise JobCancelled()
            if count==0: raise ValueError('No valid pixels after nodata and denominator masking')
            raster_copy(work_path,output_path,driver='COG',compress='DEFLATE',blocksize=256,overview_resampling='average')
            mean=total/count
            stats={'mean':round(mean,6),'min':round(minimum,6),'max':round(maximum,6),'std':round(max(0,total_sq/count-mean**2)**0.5,6),
                'valid_pixels':int(count),'low_percent':round(low/count*100,2),'histogram':histogram.tolist(),
                'histogram_range':[-1,1], 'histogram_out_of_range':int(count-histogram.sum()),
                'classes':classes,'classification_note':'Index thresholds <0.2 / 0.2–0.5 / ≥0.5; not a land-cover classifier',
                'scope':'aoi' if job.parameters.get('aoi') else 'full_raster',
                'pixel_rule':'all_touched' if job.parameters.get('all_touched') else 'pixel_center',
                'algorithm_version':'spectral-v1',
                'acquired_at':raster.acquired_at, 'demo':db.get(Layer,job.layer_id).demo}
            output_reference=save_file(db,output_path)
            finished=db.execute(update(AnalysisResult).where(AnalysisResult.id==job_id,AnalysisResult.status=='running').values(statistics=stats,output_path=output_reference,status='completed',progress=100,completed_at=now()))
            if not finished.rowcount: raise JobCancelled()
            baseline=db.get(AnalysisResult,job.parameters.get('baseline_id')) if job.parameters.get('baseline_id') else None
            if baseline:
                delta=mean-baseline.statistics['mean']; stats['delta']=round(delta,6)
                if delta < -job.parameters['anomaly_threshold']:
                    db.add(Anomaly(code=code(db,dated('ANL-ANO')),analysis_id=job.id,severity='high',message=f'{job.index_name}: mean decreased by {abs(delta):.3f} relative to {baseline.code}'))
            if low/count>0.2:
                db.add(Anomaly(code=code(db,dated('ANL-ANO')),analysis_id=job.id,severity='medium',message=f'{low/count*100:.1f}% of valid pixels below {job.parameters["low_threshold"]:.2f} ({job.index_name})'))
            job.statistics=stats; job.output_path=output_reference; job.status='completed'; job.progress=100; job.completed_at=now()
            audit(db,None,'analysis.completed',job.code,valid_pixels=int(count)); db.commit()
        except JobCancelled:
            db.rollback()
            output_path.unlink(missing_ok=True)
        except Exception as exc:
            db.rollback()
            job=db.get(AnalysisResult,job_id)
            if job.status!='running':
                output_path.unlink(missing_ok=True)
                return
            changed=db.execute(update(AnalysisResult).where(AnalysisResult.id==job_id,AnalysisResult.status=='running').values(status='failed',error='Raster processing failed. Check source data and parameters; contact support with the analysis code.',completed_at=now()))
            if not changed.rowcount:
                db.rollback(); output_path.unlink(missing_ok=True); return
            output_path.unlink(missing_ok=True)
            audit(db,None,'analysis.failed',job.code); db.commit()
            log.exception('Analysis %s failed',job_id)
        finally:
            work_path.unlink(missing_ok=True)

def recover_stale_jobs():
    with SessionLocal() as db:
        cutoff=now()-timedelta(minutes=6 if SERVERLESS else 35)
        for job in db.scalars(select(AnalysisResult).where(AnalysisResult.status=='running',AnalysisResult.heartbeat_at<cutoff)):
            changed=db.execute(update(AnalysisResult).where(AnalysisResult.id==job.id,AnalysisResult.status=='running',AnalysisResult.heartbeat_at<cutoff).values(status='failed',error='Worker stopped responding. Run a new analysis.',completed_at=now()))
            if changed.rowcount: audit(db,None,'analysis.worker_lost',job.code)
        db.commit()

if REDIS_URL:
    from celery import Celery
    celery_app=Celery('agro',broker=REDIS_URL,backend=REDIS_URL)
    celery_app.conf.update(task_serializer='json',accept_content=['json'],result_serializer='json',task_track_started=True,
        worker_prefetch_multiplier=1,task_time_limit=1800,broker_connection_retry_on_startup=True)
    analyze_task=celery_app.task(name='agro.analyze')(run_analysis)
    celery_app.task(name='agro.recover')(recover_stale_jobs)
    from .queueing import drain_outbox
    celery_app.task(name='agro.outbox')(drain_outbox)
    celery_app.conf.beat_schedule={'recover-stale':{'task':'agro.recover','schedule':60.0},'deliver-outbox':{'task':'agro.outbox','schedule':10.0}}
else: celery_app=None

def dispatch(job_id):
    if SERVERLESS: run_analysis(job_id)
    elif REDIS_URL: analyze_task.delay(job_id)
    else: executor.submit(run_analysis,job_id)
