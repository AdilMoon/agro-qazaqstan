"""Bounded Sentinel-2 discovery and local, cloud-masked reflectance imports."""
import hashlib
import io
import json
import math
import re
import threading
from datetime import date
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlsplit

import httpx
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Response, Path as PathParameter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, text
from shapely.geometry import box, shape
from . import config
from .auth import roles, rate_limit, optional_user
from .db import get_db
from .models import Layer, RasterDataset
from .services import code, dated, audit, public_layer, get_layer
from .tenancy import require_editor

router = APIRouter(prefix='/api/satellites', tags=['Satellite imagery'])
ENDPOINT = 'https://earth-search.aws.element84.com/v1'
COLLECTION = 'sentinel-2-c1-l2a'
SCENE_PATTERN = r'^S2[A-C]_T[0-9]{2}[A-Z]{3}_[0-9]{8}T[0-9]{6}_L2A$'
ASSET_HOST = 'e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com'
BANDS = {'blue': 1, 'green': 2, 'red': 3, 'nir': 4}
IMPORT_VERSION = 'sentinel-c1-reflectance-scl-v2-20m'
slots = threading.BoundedSemaphore(2)
reader = roles('ADM', 'ANL', 'FRM')
PRESETS = [
    {'id':'akmola','name':'Ақмола','bbox':[69.3,51.0,69.4,51.1]},
    {'id':'kostanay','name':'Қостанай','bbox':[63.5,53.0,63.6,53.1]},
    {'id':'north','name':'Солтүстік Қазақстан','bbox':[69.1,54.5,69.2,54.6]},
    {'id':'pavlodar','name':'Павлодар','bbox':[76.8,52.1,76.9,52.2]},
    {'id':'turkistan','name':'Түркістан','bbox':[68.2,43.1,68.3,43.2]},
]


class Area(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    bbox: tuple[float, float, float, float]

    @model_validator(mode='after')
    def valid_area(self):
        w,s,e,n = self.bbox
        if not (-180 <= w < e <= 180 and -80 <= s < n <= 80):
            raise ValueError('Invalid WGS84 bounding box')
        if e-w > .200001 or n-s > .200001 or min(e-w,n-s) < .001:
            raise ValueError('Each side must be between 0.001 and 0.2 degrees')
        return self


class Search(Area):
    date_from: date
    date_to: date
    cloud_cover: float = Field(default=25, ge=0, le=100)
    limit: int = Field(default=12, ge=1, le=30)

    @model_validator(mode='after')
    def dates(self):
        if not date(2017,1,1) <= self.date_from <= self.date_to <= date.today():
            raise ValueError('Choose past dates from 2017 onwards')
        if (self.date_to-self.date_from).days > 366:
            raise ValueError('Search at most one year at a time')
        return self


class Import(Area):
    item_id: str = Field(pattern=SCENE_PATTERN, max_length=80)
    region: str = Field(default='Қазақстан', min_length=2, max_length=100)


def provider_json(path, params=None):
    try:
        with httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=False) as client:
            with client.stream('GET', ENDPOINT+path, params=params) as response:
                if response.status_code == 404: raise HTTPException(404, 'Satellite scene not found')
                response.raise_for_status()
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > 8_000_000: raise HTTPException(502, 'Satellite catalog response is too large')
                return json.loads(chunks)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, 'Satellite catalog unavailable; retry later') from exc


def asset_url(asset):
    url = asset['href']
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com'
        or parsed.query or parsed.fragment or '..' in parsed.path
        or not re.fullmatch(r'/sentinel-2-c1-l2a/[A-Za-z0-9/_-]+\.tif', parsed.path)):
        raise HTTPException(502, 'Unsupported satellite asset location')
    return url


def thumbnail_url(item, scene_id):
    if item.get('id') != scene_id or item.get('collection') != COLLECTION:
        raise HTTPException(502, 'Mismatched satellite scene')
    asset = item.get('assets', {}).get('thumbnail', {})
    url = asset.get('href')
    if not isinstance(url, str): raise HTTPException(404, 'Scene preview unavailable')
    parsed = urlsplit(url)
    # Never fetch user-supplied URLs or follow redirects, even from catalog metadata.
    if (parsed.scheme != 'https' or parsed.netloc != ASSET_HOST or parsed.query or parsed.fragment
        or '..' in parsed.path or not re.fullmatch(
            r'/sentinel-2-c1-l2a/[A-Za-z0-9/_-]+/' + re.escape(scene_id) + r'/L2A_PVI\.jpg', parsed.path)):
        raise HTTPException(502, 'Unsupported satellite preview location')
    return url


def fetch_thumbnail(url):
    from PIL import Image, UnidentifiedImageError
    try:
        with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False) as client:
            with client.stream('GET', url) as response:
                if response.status_code == 404: raise HTTPException(404, 'Scene preview unavailable')
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    data.extend(chunk)
                    if len(data) > 2_000_000: raise HTTPException(502, 'Satellite preview too large')
        with Image.open(io.BytesIO(data)) as image:
            if image.format != 'JPEG' or image.width * image.height > 4_000_000:
                raise HTTPException(502, 'Unsupported satellite preview image')
            image.thumbnail((1024, 1024))
            output = io.BytesIO()
            image.convert('RGB').save(output, format='JPEG', quality=85)
            return output.getvalue()
    except httpx.HTTPError as exc:
        raise HTTPException(503, 'Satellite preview unavailable; retry later') from exc
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(502, 'Invalid satellite preview image') from exc


@router.get('/scenes/{scene_id}/preview.jpg')
def scene_preview(scene_id: str = PathParameter(pattern=SCENE_PATTERN, max_length=80), user=Depends(reader)):
    rate_limit('satellite-preview:' + user.id, 60, 60)
    item = provider_json('/collections/' + COLLECTION + '/items/' + scene_id)
    data = fetch_thumbnail(thumbnail_url(item, scene_id))
    return Response(data, media_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})


def normalize_item(item):
    if item.get('collection') != COLLECTION: raise ValueError('Unexpected collection')
    p = item['properties']
    for band in (*BANDS, 'scl'): asset_url(item['assets'][band])
    return dict(id=item['id'], acquired_at=p['datetime'], cloud_cover=p.get('eo:cloud_cover'),
        platform=p.get('platform','sentinel-2'), bbox=item['bbox'], collection=COLLECTION,
        source_url=ENDPOINT+'/collections/'+COLLECTION+'/items/'+item['id'])


@router.get('/presets')
def presets(user=Depends(reader)):
    return dict(items=PRESETS, collection=COLLECTION, resolution_m=20, provider='Earth Search / Element 84')


@router.post('/search')
def search(body: Search, user=Depends(reader)):
    rate_limit('satellite-search:'+user.id, 30, 60)
    data = provider_json('/search', dict(collections=COLLECTION, bbox=','.join(map(str,body.bbox)),
        datetime=f'{body.date_from}T00:00:00Z/{body.date_to}T23:59:59Z', limit=body.limit,
        query=json.dumps({'eo:cloud_cover': {'lte':body.cloud_cover}}), sortby='-properties.datetime'))
    try:
        items = [normalize_item(item) for item in data['features']]
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(502, 'Unsupported satellite catalog response') from exc
    return dict(items=items, returned=len(items), limit=body.limit,
        more_available=any(link.get('rel')=='next' for link in data.get('links',[])),
        provider='Earth Search / Element 84', resolution_m=20)


def read_asset(asset, crs, transform, width, height):
    import rasterio
    from rasterio.vrt import WarpedVRT
    from rasterio.enums import Resampling
    with rasterio.open(asset_url(asset)) as source:
        with WarpedVRT(source, crs=crs, transform=transform, width=width, height=height,
                       resampling=Resampling.nearest, nodata=0) as vrt:
            return vrt.read(1, masked=True).astype('float32').filled(np.nan)


def corrected(values, asset):
    calibration = asset['raster:bands'][0]
    scale, offset = float(calibration['scale']), float(calibration.get('offset',0))
    if not math.isfinite(scale) or not math.isfinite(offset) or not 0 < scale <= 1:
        raise ValueError('Invalid reflectance calibration')
    return values * scale + offset


def download_crop(item, bbox, path):
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import transform_bounds
    from rasterio.shutil import copy as raster_copy
    epsg = int(item['properties']['proj:epsg'])
    if not (32601 <= epsg <= 32660 or 32701 <= epsg <= 32760):
        raise HTTPException(502, 'Unsupported source projection')
    crs = f'EPSG:{epsg}'
    w,s,e,n = transform_bounds('EPSG:4326', crs, *bbox)
    w,s,e,n = math.floor(w/20)*20,math.floor(s/20)*20,math.ceil(e/20)*20,math.ceil(n/20)*20
    width,height = round((e-w)/20),round((n-s)/20)
    if not 0 < width*height <= 2_000_000: raise HTTPException(422, 'Import exceeds two million pixels')
    transform = from_origin(w,n,20,20)
    work = path.with_suffix('.work.tif')
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',
                          GDAL_HTTP_TIMEOUT='30', GDAL_HTTP_CONNECTTIMEOUT='10', GDAL_HTTP_MAX_RETRY='1',
                          GDAL_HTTP_RETRY_DELAY='1', GDAL_PAM_ENABLED='NO', VSI_CACHE=False):
            scl = read_asset(item['assets']['scl'],crs,transform,width,height)
            valid = np.isin(scl,[4,5,6,7])
            arrays = []
            for band in BANDS:
                a = corrected(read_asset(item['assets'][band],crs,transform,width,height),item['assets'][band])
                # Negative surface reflectance is unsuitable for these ratios; mask, never clip.
                valid &= np.isfinite(a) & (a >= 0)
                arrays.append(a)
        valid_percent = float(valid.mean()*100)
        if valid_percent < .5: raise HTTPException(422, 'Less than 0.5% clear pixels in this area; choose another scene')
        with rasterio.open(work,'w',driver='GTiff',width=width,height=height,count=4,crs=crs,
                           transform=transform,dtype='float32',nodata=-9999,compress='deflate') as output:
            for i,a in enumerate(arrays,1): output.write(np.where(valid,a,-9999).astype('float32'),i)
        raster_copy(work,path,driver='COG',compress='DEFLATE',blocksize=256,overview_resampling='average')
        return dict(crs=crs,bounds=list(transform_bounds(crs,'EPSG:4326',w,s,e,n)),width=width,height=height,
                    clear_percent=round(valid_percent,2),resolution_m=20,masked_classes=[0,1,2,3,8,9,10,11])
    finally:
        work.unlink(missing_ok=True)


def import_key(body):
    return hashlib.sha256(json.dumps([IMPORT_VERSION,body.item_id,[round(v,6) for v in body.bbox]],separators=(',',':')).encode()).hexdigest()


def existing_import(db, user, key):
    return db.scalar(select(Layer).where(Layer.workspace_id==user.workspace_id,
        Layer.metadata_json['satellite_import_key'].as_string()==key))


def save_import(db, user, body, item, path, info, key):
    acquired = item['properties']['datetime'][:10]
    metadata = dict(source='Copernicus Sentinel-2 L2A / Earth Search',acquired_at=acquired,
        collection=COLLECTION,scene_id=body.item_id,source_url=ENDPOINT+'/collections/'+COLLECTION+'/items/'+body.item_id,
        satellite_import_key=key,processing_version=IMPORT_VERSION,requested_bbox=list(body.bbox),
        scene_cloud_percent=item['properties'].get('eo:cloud_cover'),bands=BANDS,scale=1,
        attribution='Contains modified Copernicus Sentinel data '+acquired[:4],
        license_url='https://registry.opendata.aws/sentinel-2-l2a-cogs/',
        calibration={b:item['assets'][b]['raster:bands'][0] for b in BANDS},**info)
    layer = Layer(code=code(db,dated('LYR-RST')),name=f'Sentinel-2 · {body.region} · {acquired}',
        owner_id=user.id,workspace_id=user.workspace_id,kind='RST',access='INT',region=body.region,demo=False,
        description='Real Sentinel-2 L2A reflectance crop; SCL cloud/shadow/snow mask; 20 m grid.',metadata_json=metadata)
    db.add(layer); db.flush()
    from .storage import save_file
    db.add(RasterDataset(layer_id=layer.id,path=save_file(db,path),bands=BANDS,bounds=info['bounds'],crs=info['crs'],scale=1,acquired_at=acquired))
    audit(db,user,'satellite.imported',layer.code,workspace_id=user.workspace_id,scene_id=body.item_id,clear_percent=info['clear_percent'])
    db.flush()
    return layer


@router.post('/imports')
def import_scene(body: Import, user=Depends(reader), db=Depends(get_db)):
    require_editor(user)
    rate_limit('satellite-import:'+user.id, 20, 3600)
    key = import_key(body)
    if not slots.acquire(blocking=False): raise HTTPException(429, 'Two satellite imports are already running; retry later')
    path = None
    try:
        if db.bind.dialect.name == 'postgresql':
            lock = int.from_bytes(hashlib.sha256((user.workspace_id+key).encode()).digest()[:8],signed=True)
            if not db.scalar(text('SELECT pg_try_advisory_xact_lock(:key)'),{'key':lock}):
                raise HTTPException(409, 'This scene and area are already being imported')
        existing = existing_import(db,user,key)
        if existing: return dict(layer=public_layer(existing),already_imported=True)
        item = provider_json('/collections/'+COLLECTION+'/items/'+body.item_id)
        normalize_item(item)
        if item['id'] != body.item_id: raise HTTPException(502, 'Mismatched scene identifier')
        if box(*body.bbox).intersection(shape(item['geometry'])).area <= 0:
            raise HTTPException(422, 'Scene does not intersect the selected area')
        path = config.DATA/'rasters'/f'{uuid4()}.tif'
        path.parent.mkdir(exist_ok=True)
        info = download_crop(item,body.bbox,path)
        layer = save_import(db,user,body,item,path,info,key)
        db.commit()
        return dict(layer=public_layer(layer),already_imported=False)
    except HTTPException:
        db.rollback()
        if path: path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        db.rollback()
        if path: path.unlink(missing_ok=True)
        raise HTTPException(502, 'Satellite import failed; no layer was saved. Retry or choose another scene.') from exc
    finally:
        slots.release()


@router.get('/layers/{layer_id}/preview.png')
def preview(layer_id: str, user=Depends(optional_user), db=Depends(get_db)):
    layer = get_layer(db,layer_id,user)
    if not layer.metadata_json.get('satellite_import_key'): raise HTTPException(404, 'Satellite preview not found')
    raster = db.scalar(select(RasterDataset).where(RasterDataset.layer_id==layer_id))
    if not raster: raise HTTPException(404, 'Satellite preview not found')
    from PIL import Image
    from .storage import open_raster
    with open_raster(raster.path) as source:
        ratio = min(1,1024/max(source.width,source.height))
        values = source.read([3,2,1],out_shape=(3,max(1,round(source.height*ratio)),max(1,round(source.width*ratio))),masked=True)
    rgb = (np.clip(values.filled(0).transpose(1,2,0)/.3,0,1)**(1/1.4)*255).astype('uint8')
    alpha = np.where(np.ma.getmaskarray(values).any(axis=0),0,255).astype('uint8')
    output = io.BytesIO(); Image.fromarray(np.dstack([rgb,alpha])).save(output,format='PNG')
    return Response(output.getvalue(),media_type='image/png',headers={'Cache-Control':'private, no-store'})
