"""Bounded spatial queries with native PostGIS filtering in deployment."""
import math
from fastapi import HTTPException
from shapely.geometry import box, shape
from sqlalchemy import select, func
from .models import Feature

def parse_bbox(value):
    if value is None: return None
    try:
        c = [float(v) for v in value.split(',')]
        if len(c) != 4 or not all(math.isfinite(v) for v in c): raise ValueError()
        w, s, e, n = c
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90): raise ValueError()
        return c
    except (ValueError, TypeError):
        raise HTTPException(422, 'bbox must be finite west,south,east,north in EPSG:4326; split antimeridian queries')

def feature_page(db, layer_id, bbox=None, offset=0, limit=1000):
    coordinates = parse_bbox(bbox)
    statement = select(Feature).where(Feature.layer_id == layer_id).order_by(Feature.id)
    if coordinates and db.bind.dialect.name == 'postgresql':
        statement = statement.where(func.ST_Intersects(Feature.geometry, func.ST_MakeEnvelope(*coordinates, 4326)))
    if coordinates and db.bind.dialect.name != 'postgresql':
        # Local SQLite compatibility only. Production filtering uses the GiST index.
        window = box(*coordinates)
        matches = [f for f in db.scalars(statement) if shape(f.geometry).intersects(window)]
        return matches[offset:offset+limit], len(matches)
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    return list(db.scalars(statement.offset(offset).limit(limit))), total

def collection(records, layer_id):
    return {'type':'FeatureCollection', 'features':[
        {'type':'Feature','id':f.id,'geometry':f.geometry,'properties':{
            **f.properties,'id':f.id,'area_ha':round(f.area_ha,2),'land_class':f.land_class,'layer_id':layer_id}}
        for f in records]}
