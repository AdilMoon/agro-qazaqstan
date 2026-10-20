"""Internal GeoServer publishing for public vector layers."""
import os
import uuid
import httpx
from sqlalchemy.engine import make_url
from fastapi import HTTPException
from .config import DATABASE_URL,GEOSERVER_URL

def publish(layer):
    if not GEOSERVER_URL or not DATABASE_URL.startswith('postgresql'):
        raise HTTPException(503,'GeoServer publishing requires Docker/PostGIS')
    if layer.access!='PUB' or layer.kind!='VEC': raise HTTPException(422,'Only PUB vector layers can be published')
    url=make_url(DATABASE_URL); identifier=str(uuid.UUID(layer.id)); name='layer_'+identifier.replace('-','')
    with httpx.Client(base_url=GEOSERVER_URL.rstrip('/')+'/rest/',auth=(os.getenv('GEOSERVER_ADMIN_USER','admin'),os.environ.get('GEOSERVER_ADMIN_PASSWORD','')),timeout=25,trust_env=False) as client:
        if client.get('workspaces/agro.json').status_code==404:
            client.post('workspaces',json={'workspace':{'name':'agro'}}).raise_for_status()
        if client.get('workspaces/agro/datastores/agro.json').status_code==404:
            params={'host':url.host,'port':str(url.port or 5432),'database':url.database,'user':url.username,'passwd':url.password,'dbtype':'postgis','schema':'public','Expose primary keys':'true'}
            client.post('workspaces/agro/datastores',json={'dataStore':{'name':'agro','connectionParameters':{'entry':[{'@key':k,'$':v} for k,v in params.items()]}}}).raise_for_status()
        if client.get(f'workspaces/agro/datastores/agro/featuretypes/{name}.json').status_code==404:
            sql=f"SELECT f.id, f.geometry, f.area_ha, f.land_class FROM features f JOIN layers l ON l.id=f.layer_id WHERE f.layer_id='{identifier}' AND l.access='PUB'"
            payload={'featureType':{'name':name,'nativeName':name,'title':layer.name,'srs':'EPSG:4326','enabled':True,'metadata':{'entry':{'@key':'JDBC_VIRTUAL_TABLE','virtualTable':{'name':name,'sql':sql,'escapeSql':False,'keyColumn':'id','geometry':{'name':'geometry','type':'Geometry','srid':4326}}}}}}
            client.post('workspaces/agro/datastores/agro/featuretypes',json=payload).raise_for_status()
    return {'workspace':'agro','name':name,'wms_layer':'agro:'+name,'internal_wms':GEOSERVER_URL.rstrip('/')+'/agro/wms'}
