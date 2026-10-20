import numpy as np
import pytest
from app.geo import spectral_index,validate_geojson
from fastapi import HTTPException

@pytest.mark.parametrize('name,expected',[('NDVI',.5),('EVI',2.5*.4/(.6+6*.2-7.5*.1+1)),('SAVI',1.5*.4/(.6+.2+.5)),('NDWI',-.5)])
def test_known_reflectance(name,expected):
    result=spectral_index(name,{'nir':np.array([.6]),'red':np.array([.2]),'blue':np.array([.1]),'green':np.array([.2])})
    assert result[0]==pytest.approx(expected,abs=1e-6)

def test_masks_and_missing_band():
    result=spectral_index('NDVI',{'nir':np.array([0,np.nan,.5]),'red':np.array([0,.2,.5])})
    assert np.isnan(result[:2]).all(); assert result[2]==0
    with pytest.raises(ValueError): spectral_index('EVI',{'nir':np.array([.5]),'red':np.array([.2])})

def test_geojson_crs_and_topology(polygon):
    polygon['crs']={'properties':{'name':'EPSG:3857'}}
    with pytest.raises(HTTPException): validate_geojson(polygon)
    with pytest.raises(HTTPException): validate_geojson({'type':'FeatureCollection','features':[]})
