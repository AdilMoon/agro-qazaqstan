"""Authorized XYZ tiles from result COGs, without loading the entire raster."""
import io
import math
from fastapi import APIRouter, Depends, HTTPException, Response
from .db import get_db
from .auth import optional_user
router=APIRouter(prefix='/api',tags=['Map'])

@router.get('/analyses/{job_id}/tiles/{z}/{x}/{y}.png')
def result_tile(job_id:str,z:int,x:int,y:int,user=Depends(optional_user),db=Depends(get_db)):
    if not 0<=z<=20 or not 0<=x<2**z or not 0<=y<2**z:
        raise HTTPException(422,'Invalid XYZ tile coordinate')
    from .main import completed_job
    job=completed_job(db,job_id,user)
    import numpy as np
    import rasterio
    from rasterio.vrt import WarpedVRT
    from rasterio.transform import from_bounds
    from rasterio.enums import Resampling
    from PIL import Image
    half=20037508.342789244
    span=2*half/(2**z)
    west=-half+x*span; north=half-y*span
    transform=from_bounds(west,north-span,west+span,north,256,256)
    from .storage import open_raster
    with open_raster(job.output_path) as source:
        with WarpedVRT(source,crs='EPSG:3857',transform=transform,width=256,height=256,
                       nodata=-9999,resampling=Resampling.bilinear) as vrt:
            values=vrt.read(1,masked=True)
    normalized=np.clip((values.filled(-1)+1)/2,0,1)
    stops=np.array([[128,41,31],[232,150,55],[241,213,95],[135,184,75],[19,112,69]],dtype=float)
    rgb=np.stack([np.interp(normalized,np.linspace(0,1,5),stops[:,i]) for i in range(3)],axis=-1).astype('uint8')
    alpha=np.where(np.ma.getmaskarray(values),0,220).astype('uint8')
    buffer=io.BytesIO()
    Image.fromarray(np.dstack([rgb,alpha])).save(buffer,format='PNG')
    return Response(buffer.getvalue(),media_type='image/png',headers={'Cache-Control':'private, no-store'})
