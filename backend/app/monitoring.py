"""Comparable aggregate time series; does not claim pixelwise change detection."""
from datetime import date
import math
import csv
import io
from typing import Literal
from pydantic import BaseModel
from fastapi.responses import Response
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from shapely.geometry import shape
from .auth import roles
from .db import get_db
from .models import AnalysisResult, RasterDataset, Layer
from .services import get_layer, layer_visibility
from .agronomy import field_access
router=APIRouter(prefix='/api',tags=['Monitoring'])

def same_aoi(first,second):
    a,b=first.parameters.get('aoi'),second.parameters.get('aoi')
    if (a is None)!=(b is None): return False
    return (a is None or shape(a).equals(shape(b))) and first.parameters.get('all_touched',False)==second.parameters.get('all_touched',False)

def completed(db,job_id,user):
    job=db.get(AnalysisResult,job_id)
    if not job: raise HTTPException(404,'Analysis not found')
    get_layer(db,job.layer_id,user)
    if job.status!='completed': raise HTTPException(409,'Both analyses must be completed')
    raster=db.scalar(select(RasterDataset).where(RasterDataset.layer_id==job.layer_id))
    if not raster: raise HTTPException(409,'Source raster metadata unavailable')
    if not finite_number(job.statistics.get('mean')):
        raise HTTPException(409,'Analysis has no finite mean')
    return job,raster

def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class ComparisonObservation(BaseModel):
    id: str
    code: str
    acquired_at: date
    mean: float
    valid_pixels: int | None
    low_percent: float | None
    low_threshold: float | None
    demo: bool


class ComparisonResult(BaseModel):
    index: str
    first: ComparisonObservation
    second: ComparisonObservation
    mean_delta: float
    relative_delta_percent: float | None
    days_between: int
    low_percent_delta: float | None
    valid_pixels_delta_percent: float | None
    scope: Literal['whole_layer', 'aoi']
    method: Literal['difference_of_aggregate_means']
    warnings: list[str]
    limitations: list[str]


def comparison_result(first_id, second_id, user, db):
    if first_id == second_id: raise HTTPException(422, 'Select two different analyses')
    first, r1 = completed(db, first_id, user)
    second, r2 = completed(db, second_id, user)
    if first.index_name != second.index_name or not same_aoi(first, second):
        raise HTTPException(422, 'Use the same index, AOI and pixel inclusion rule')
    if any(len(r.bounds) != 4 or not all(finite_number(v) for v in r.bounds) for r in (r1, r2)):
        raise HTTPException(409, 'Source raster bounds unavailable')
    if any(abs(a-b) > 1e-4 for a,b in zip(r1.bounds, r2.bounds)):
        raise HTTPException(422, 'Source raster extents must match')
    try:
        d1, d2 = date.fromisoformat(r1.acquired_at), date.fromisoformat(r2.acquired_at)
    except (ValueError, TypeError):
        raise HTTPException(409, 'Source acquisition date unavailable')
    if d1 > d2: raise HTTPException(422, 'First analysis must not be later than second')
    def item(job, raster):
        statistics = job.statistics
        pixels = statistics.get('valid_pixels')
        threshold = job.parameters.get('low_threshold', .2)
        low = statistics.get('low_percent')
        layer = db.get(Layer, job.layer_id)
        return dict(id=job.id, code=job.code, acquired_at=raster.acquired_at, mean=statistics['mean'],
            valid_pixels=pixels if type(pixels) is int and pixels >= 0 else None,
            low_percent=low if finite_number(low) and 0 <= low <= 100 else None,
            low_threshold=threshold if finite_number(threshold) else None,
            demo=bool(layer.demo or statistics.get('demo')))
    a, b = item(first, r1), item(second, r2)
    difference = b['mean'] - a['mean']
    coverage = (b['valid_pixels'] - a['valid_pixels']) / a['valid_pixels'] * 100 if a['valid_pixels'] and b['valid_pixels'] is not None else None
    equal_threshold = a['low_threshold'] is not None and a['low_threshold'] == b['low_threshold']
    low_delta = b['low_percent'] - a['low_percent'] if equal_threshold and a['low_percent'] is not None and b['low_percent'] is not None else None
    warnings = []
    if d1 == d2: warnings.append('same_acquisition_date')
    if a['demo'] or b['demo']: warnings.append('synthetic_data')
    if not equal_threshold: warnings.append('different_low_thresholds')
    if coverage is None: warnings.append('coverage_unavailable')
    elif abs(coverage) > 10: warnings.append('coverage_changed')
    if r1.crs != r2.crs: warnings.append('different_source_crs')
    if abs(a['mean']) <= 1e-9: warnings.append('zero_baseline')
    return ComparisonResult(index=first.index_name, first=a, second=b, mean_delta=round(difference, 6),
        relative_delta_percent=round(difference / abs(a['mean']) * 100, 3) if abs(a['mean']) > 1e-9 else None,
        days_between=(d2-d1).days, low_percent_delta=round(low_delta, 3) if low_delta is not None else None,
        valid_pixels_delta_percent=round(coverage, 3) if coverage is not None else None,
        scope='aoi' if first.parameters.get('aoi') is not None else 'whole_layer',
        method='difference_of_aggregate_means', warnings=warnings,
        limitations=['Not pixelwise change detection', 'Cloud masks, resolution and valid-pixel coverage may differ',
            'Relative percentage uses absolute baseline mean and is undefined at zero'])


@router.get('/analysis-comparisons', response_model=ComparisonResult)
def compare(first_id: str, second_id: str, user=Depends(roles('ADM','ANL','FRM')), db=Depends(get_db)):
    return comparison_result(first_id, second_id, user, db)


@router.get('/analysis-comparisons/export')
def export_comparison(first_id: str, second_id: str, user=Depends(roles('ADM','ANL','FRM')), db=Depends(get_db)):
    result = comparison_result(first_id, second_id, user, db).model_dump(mode='json')
    from .calendar import spreadsheet_cell
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    writer.writerow(['metric', 'first', 'second', 'change'])
    for key, delta in [('code', None), ('acquired_at', None), ('mean', 'mean_delta'),
                       ('valid_pixels', None), ('low_threshold', None), ('low_percent', 'low_percent_delta'), ('demo', None)]:
        values = [key, result['first'][key], result['second'][key], result.get(delta) if delta else None]
        writer.writerow([spreadsheet_cell(v) if isinstance(v, str) else v for v in values])
    for key in ['index', 'scope', 'method', 'days_between', 'relative_delta_percent', 'valid_pixels_delta_percent', 'warnings', 'limitations']:
        value = result[key]
        writer.writerow([key, spreadsheet_cell('; '.join(value) if isinstance(value, list) else value)])
    return Response(('\ufeff' + buffer.getvalue()).encode('utf-8'), media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename="agro-comparison.csv"', 'Cache-Control': 'no-store'})


@router.get('/fields/{field_id}/timeline')
def field_timeline(field_id:str,index:str=Query('NDVI',pattern='^(NDVI|EVI|SAVI|NDWI)$'),
    date_from:date|None=None,date_to:date|None=None,all_touched:bool=False,
    user=Depends(roles('ADM','ANL','FRM')),db=Depends(get_db)):
    field,_=field_access(db,field_id,user)
    if date_from and date_to and date_from>date_to: raise HTTPException(422,'Invalid date range')
    query=select(AnalysisResult,RasterDataset).join(RasterDataset,AnalysisResult.layer_id==RasterDataset.layer_id).join(Layer,Layer.id==AnalysisResult.layer_id).where(
        Layer.workspace_id==user.workspace_id,layer_visibility(user),AnalysisResult.index_name==index,AnalysisResult.status=='completed')
    if date_from: query=query.where(RasterDataset.acquired_at>=date_from.isoformat())
    if date_to: query=query.where(RasterDataset.acquired_at<=date_to.isoformat())
    count=db.scalar(select(func.count()).select_from(query.subquery()))
    if count>2000: raise HTTPException(422,'More than 2000 candidate results; narrow the date range')
    boundary=shape(field.geometry)
    items=[]
    for job,raster in db.execute(query.order_by(RasterDataset.acquired_at,AnalysisResult.created_at,AnalysisResult.id)):
        aoi=job.parameters.get('aoi')
        if aoi and job.parameters.get('all_touched',False)==all_touched and boundary.equals(shape(aoi)):
            items.append({'analysis_id':job.id,'code':job.code,'date':raster.acquired_at,'mean':job.statistics.get('mean'),
                'valid_pixels':job.statistics.get('valid_pixels'),'low_percent':job.statistics.get('low_percent')})
    return {'field_id':field_id,'index':index,'all_touched':all_touched,'items':items,'total':len(items),
        'scope':'exact_field_geometry','note':'Includes all matching runs, including repeated analyses on the same date; not a pixelwise change series.'}
