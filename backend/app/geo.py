import io
import json
import zipfile
from pathlib import Path
import numpy as np
from fastapi import HTTPException
from shapely.geometry import shape, mapping
from shapely.ops import transform
from shapely import orient_polygons
from shapely.errors import GEOSException
from pyproj import CRS, Transformer, Geod
from .config import DATA

GEOD = Geod(ellps='WGS84')
LAND_CLASSES = {100,200,300,400,500,600,700}

def validate_geojson(document):
    if not isinstance(document,dict): raise HTTPException(422, 'GeoJSON must be an object')
    if document.get('type') == 'Feature': features = [document]
    elif document.get('type') == 'FeatureCollection': features = document.get('features', [])
    else: raise HTTPException(422, 'Expected a GeoJSON FeatureCollection or Feature')
    if not features or len(features) > 10000: raise HTTPException(422, 'Upload 1–10,000 features')
    # RFC 7946 uses WGS84 only. Explicit alternate CRS must be transformed first.
    crs = document.get('crs', {}).get('properties', {}).get('name', '')
    if crs and not (crs.endswith('4326') or crs.endswith('CRS84')): raise HTTPException(422, 'GeoJSON must use EPSG:4326')
    result = []
    for i, feature in enumerate(features):
        try:
            geom = shape(feature['geometry'])
            if geom.geom_type not in ('Polygon','MultiPolygon','Point','MultiPoint','LineString','MultiLineString'):
                raise ValueError('Unsupported geometry type')
            if geom.is_empty or not geom.is_valid: raise ValueError('Empty or invalid geometry')
            west,south,east,north = geom.bounds
            if not np.all(np.isfinite(geom.bounds)) or west < -180 or east > 180 or south < -90 or north > 90:
                raise ValueError('Coordinates must use EPSG:4326')
            props = feature.get('properties') or {}
            if not isinstance(props,dict) or len(json.dumps(props)) > 20000: raise ValueError('Invalid properties')
            land_class = int(props.get('land_class',100))
            if land_class not in LAND_CLASSES: raise ValueError('Unknown land class')
            area = abs(GEOD.geometry_area_perimeter(orient_polygons(geom))[0])/10000 if geom.geom_type in ('Polygon','MultiPolygon') else 0
            result.append(dict(geometry=mapping(geom), properties=props, land_class=land_class, area_ha=area))
        except (ValueError,KeyError,TypeError,GEOSException,OverflowError) as exc:
            raise HTTPException(422, f'Feature {i+1}: {exc}') from exc
    return result

def read_shapefile(content):
    import shapefile
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = archive.namelist()
            if sum(x.file_size for x in archive.infolist()) > 100*1024*1024 or len(names)>30:
                raise ValueError('Archive is too large')
            shps = [x for x in names if x.lower().endswith('.shp')]
            if len(shps) != 1: raise ValueError('ZIP must contain exactly one Shapefile')
            stem = shps[0][:-4]
            lookup = {n.lower():n for n in names}
            def read(ext):
                n = lookup.get((stem+ext).lower())
                if not n: raise ValueError(f'Missing {ext} file')
                return archive.read(n)
            crs = CRS.from_wkt(read('.prj').decode('utf-8-sig'))
            transformer = Transformer.from_crs(crs,4326,always_xy=True)
            reader = shapefile.Reader(shp=io.BytesIO(read('.shp')), shx=io.BytesIO(read('.shx')), dbf=io.BytesIO(read('.dbf')), encoding='utf-8')
            if len(reader)>10000: raise ValueError('Too many features')
            features=[]
            for record in reader.iterShapeRecords():
                geom = transform(transformer.transform, shape(record.shape.__geo_interface__))
                features.append({'type':'Feature','geometry':mapping(geom),'properties':record.record.as_dict()})
            return {'type':'FeatureCollection','features':features}
    except Exception as exc: raise HTTPException(422, f'Invalid Shapefile ZIP: {exc}') from exc

def inspect_raster(path, bands, scale):
    import rasterio
    from rasterio.warp import transform_bounds
    try:
        with rasterio.open(path) as src:
            if src.driver != 'GTiff' or not src.crs: raise ValueError('Georeferenced GeoTIFF is required')
            from .config import SERVERLESS
            maximum = 2_000_000 if SERVERLESS else 100_000_000
            if src.width*src.height > maximum: raise ValueError(f'Raster exceeds {maximum} pixels')
            if not bands or any(not isinstance(v,int) or v<1 or v>src.count for v in bands.values()): raise ValueError('Band mapping exceeds raster band count')
            if any(k not in ('blue','green','red','nir') for k in bands): raise ValueError('Unknown spectral band')
            if not 0 < scale <= 1: raise ValueError('Reflectance scale must be in (0,1]')
            bounds=list(transform_bounds(src.crs,'EPSG:4326',*src.bounds))
            return {'bounds':bounds, 'crs':str(src.crs), 'width':src.width, 'height':src.height, 'count':src.count}
    except Exception as exc: raise HTTPException(422, f'Invalid raster: {exc}') from exc

def spectral_index(name, bands):
    """Reflectance arrays with nodata represented as NaN; no silent clipping."""
    required = {'NDVI':['nir','red'], 'EVI':['nir','red','blue'], 'SAVI':['nir','red'], 'NDWI':['green','nir']}[name]
    if any(k not in bands for k in required): raise ValueError(f'{name} requires {", ".join(required)} bands')
    b = {k:np.asarray(v,dtype=np.float32) for k,v in bands.items()}
    n=b['nir']
    if name=='NDVI': numerator,denominator=n-b['red'],n+b['red']
    elif name=='EVI': numerator,denominator=2.5*(n-b['red']),n+6*b['red']-7.5*b['blue']+1
    elif name=='SAVI': numerator,denominator=1.5*(n-b['red']),n+b['red']+0.5
    else: numerator,denominator=b['green']-n,b['green']+n
    with np.errstate(divide='ignore',invalid='ignore'):
        output=np.where(np.abs(denominator)>1e-8,numerator/denominator,np.nan)
    return np.where(np.isfinite(output),output,np.nan).astype(np.float32)
