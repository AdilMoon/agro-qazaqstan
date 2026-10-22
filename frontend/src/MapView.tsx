import {useEffect,useRef,useState} from 'react';
import * as maplibregl from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
maplibregl.setWorkerUrl(workerUrl);
import type {Map as GLMap,GeoJSONSource} from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import {Search,Layers,LocateFixed,Ruler,SquareDashed,Trash2,X,ChevronDown,MapPin,Maximize2} from 'lucide-react';
import distance from '@turf/distance';
import area from '@turf/area';
import {api,workspaceHeaders} from './api';
import type {Layer,Analysis} from './api';
import {fmt} from './i18n';
import type {Lang} from './i18n';

type Props={layers:Layer[];analysis?:Analysis;lang:Lang;t:(key:string)=>string;compact?:boolean;onExpand?:()=>void;region:string};
type Field={name?:string;crop?:string;area_ha?:number;ndvi?:number;land_class?:number;demo?:boolean};
const empty:GeoJSON.FeatureCollection={type:'FeatureCollection',features:[]};
const tileSources={light:'https://tile.openstreetmap.org/{z}/{x}/{y}.png',terrain:'https://tile.openstreetmap.org/{z}/{x}/{y}.png'};

export default function MapView({layers,analysis,lang,t,compact=false,onExpand,region}:Props){
  const container=useRef<HTMLDivElement>(null);const map=useRef<GLMap|null>(null);
  const markers=useRef<Record<string,maplibregl.Marker>>({});
  const [ready,setReady]=useState(false);const [visible,setVisible]=useState<Record<string,boolean>>({});
  const [opacity,setOpacity]=useState(.7);const [panel,setPanel]=useState(!compact);const [selected,setSelected]=useState<Field|null>(null);
  const [query,setQuery]=useState('');const [results,setResults]=useState<{name:string;center:[number,number]}[]>([]);
  const [mode,setMode]=useState<'distance'|'area'|null>(null);const modeRef=useRef(mode);const [points,setPoints]=useState<[number,number][]>([]);
  const [tileError,setTileError]=useState(false);const [dataError,setDataError]=useState('');const [basemap,setBasemap]=useState<'light'|'terrain'>('light');
  const [position,setPosition]=useState('48.00° N, 67.00° E');
  useEffect(()=>{modeRef.current=mode},[mode]);
  useEffect(()=>{
    if(!container.current)return;
    let m:GLMap;
    try{m=new maplibregl.Map({container:container.current,transformRequest:url=>{const u=new URL(url,location.href);return u.origin===location.origin&&u.pathname.startsWith('/api/')?{url:u.href,headers:workspaceHeaders(),credentials:'same-origin'}:{url}},style:{version:8,sources:{basemap:{type:'raster',tiles:[tileSources.light],tileSize:256,attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> contributors'}},layers:[{id:'background',type:'background',paint:{'background-color':'#e8eddf'}},{id:'basemap',type:'raster',source:'basemap',paint:{'raster-opacity':.85,'raster-saturation':-.85,'raster-contrast':-.1}}]},center:[67.8,48.4],zoom:4.2,minZoom:3,maxZoom:18,attributionControl:{compact:true}})}catch{setDataError('WebGL is unavailable in this browser');return}
    map.current=m;
    m.addControl(new maplibregl.NavigationControl({showCompass:false}),'top-right');
    m.addControl(new maplibregl.ScaleControl({unit:'metric'}),'bottom-left');
    m.on('load',()=>{
      m.fitBounds([[46,40.4],[87.5,55.5]],{padding:45,duration:0});
      m.addSource('measure',{type:'geojson',data:empty});
      m.addLayer({id:'measure-fill',type:'fill',source:'measure',filter:['==','$type','Polygon'],paint:{'fill-color':'#233fd9','fill-opacity':.15}});
      m.addLayer({id:'measure-line',type:'line',source:'measure',filter:['!=','$type','Point'],paint:{'line-color':'#304dc9','line-width':3,'line-dasharray':[2,1]}});
      m.addLayer({id:'measure-points',type:'circle',source:'measure',filter:['==','$type','Point'],paint:{'circle-radius':5,'circle-color':'#fff','circle-stroke-width':2,'circle-stroke-color':'#304dc9'}});
      setReady(true);
    });
    m.on('error',e=>{if(e.error?.message.includes('tile'))setTileError(true)});
    m.on('mousemove',e=>setPosition(`${e.lngLat.lat.toFixed(3)}° N, ${e.lngLat.lng.toFixed(3)}° E`));
    m.on('click',e=>{if(modeRef.current)setPoints(previous=>[...previous,[e.lngLat.lng,e.lngLat.lat]])});
    m.on('zoom',()=>Object.values(markers.current).forEach(marker=>{marker.getElement().style.display=m.getZoom()>8.5?'none':''}));
    const observer=new ResizeObserver(()=>m.resize());observer.observe(container.current);
    return()=>{observer.disconnect();Object.values(markers.current).forEach(marker=>marker.remove());markers.current={};m.remove();map.current=null;setReady(false)};
  },[]);
  useEffect(()=>{
    if(!ready||!map.current)return;
    const m=map.current;let cancelled=false;
    const ids=new Set(layers.filter(l=>l.kind==='VEC').map(l=>'layer-'+l.id));
    for(const id of Object.keys(markers.current))if(!ids.has(id)){markers.current[id].remove();delete markers.current[id]}
    for(const sourceId of Object.keys(m.getStyle().sources)){
      if(sourceId.startsWith('layer-')&&!ids.has(sourceId)){
        for(const suffix of ['-fill','-line','-point'])if(m.getLayer(sourceId+suffix))m.removeLayer(sourceId+suffix);
        m.removeSource(sourceId);
      }
    }
    for(const layer of layers.filter(l=>l.kind==='VEC')){
      const id='layer-'+layer.id;if(m.getSource(id))continue;
      api<GeoJSON.FeatureCollection>('/layers/'+layer.id+'/features').then(data=>{
        if(cancelled||!map.current||m.getSource(id))return;
        m.addSource(id,{type:'geojson',data});
        m.addLayer({id:id+'-fill',type:'fill',source:id,filter:['==','$type','Polygon'],paint:{'fill-color':['interpolate',['linear'],['coalesce',['get','ndvi'],.55],.1,'#d79749',.3,'#b4bd50',.5,'#71a950',.8,'#208467'],'fill-opacity':opacity}},'measure-fill');
        m.addLayer({id:id+'-line',type:'line',source:id,filter:['!=','$type','Point'],paint:{'line-color':'#267651','line-width':1.4}},'measure-fill');
        m.addLayer({id:id+'-point',type:'circle',source:id,filter:['==','$type','Point'],paint:{'circle-color':'#1d7854','circle-radius':6,'circle-stroke-color':'#fff','circle-stroke-width':2}},'measure-fill');
        const extent=new maplibregl.LngLatBounds();
        function collect(coords:unknown){if(Array.isArray(coords)){if(typeof coords[0]==='number'&&typeof coords[1]==='number')extent.extend([coords[0],coords[1]]);else coords.forEach(collect)}}
        data.features.forEach(f=>{if(f.geometry.type!=='GeometryCollection')collect(f.geometry.coordinates)});
        if(!extent.isEmpty()){
          const button=document.createElement('button');button.className='region-marker';button.setAttribute('aria-label',layer.region+' · '+data.features.length);
          const count=document.createElement('b');count.textContent=String(data.features.length);const label=document.createElement('span');label.textContent=layer.region;button.append(count,label);
          button.onclick=()=>m.fitBounds(extent,{padding:90,maxZoom:11});
          markers.current[id]=new maplibregl.Marker({element:button}).setLngLat(extent.getCenter()).addTo(m);
        }
        for(const suffix of ['-fill','-point']){
          m.on('click',id+suffix,e=>{if(!modeRef.current&&e.features?.[0])setSelected(e.features[0].properties as Field)});
          m.on('mouseenter',id+suffix,()=>{m.getCanvas().style.cursor='pointer'});
          m.on('mouseleave',id+suffix,()=>{m.getCanvas().style.cursor=''})
        }
      }).catch(e=>setDataError(e.message));
    }
    return()=>{cancelled=true};
  },[layers,ready]); // style controls have their own effect
  useEffect(()=>{
    if(!ready||!map.current)return;const m=map.current;
    const apply=()=>{
      if(m.getLayer('index-raster'))m.setPaintProperty('index-raster','raster-opacity',opacity);
      for(const layer of layers.filter(l=>l.kind==='VEC')){
        const marker=markers.current['layer-'+layer.id];
        if(marker)marker.getElement().style.visibility=visible[layer.id]===false||(region&&layer.region!==region)?'hidden':'visible';
      }
      for(const layer of layers.filter(l=>l.kind==='VEC'))for(const suffix of ['-fill','-line','-point']){
      const id='layer-'+layer.id+suffix;if(m.getLayer(id)){
        m.setLayoutProperty(id,'visibility',visible[layer.id]===false||(region&&layer.region!==region)?'none':'visible');
        if(suffix==='-fill')m.setPaintProperty(id,'fill-opacity',opacity);
      }
    }};apply();m.on('sourcedata',apply);return()=>{m.off('sourcedata',apply)};
  },[visible,opacity,region,layers,ready]);
  useEffect(()=>{
    if(!ready||!map.current)return;const m=map.current;
    m.setPaintProperty('basemap','raster-saturation',basemap==='light'?-.85:0);m.setPaintProperty('basemap','raster-opacity',basemap==='light'?.85:1);setTileError(false);
  },[basemap,ready]);
  useEffect(()=>{
    if(!ready||!map.current)return;const m=map.current;
    if(m.getLayer('index-raster'))m.removeLayer('index-raster');if(m.getSource('index-raster'))m.removeSource('index-raster');
    const layer=layers.find(l=>l.id===analysis?.layer_id);const bounds=layer?.metadata.bounds;
    if(analysis?.status==='completed'&&bounds){const [w,s,e,n]=bounds;
      m.addSource('index-raster',{type:'image',url:`/api/analyses/${analysis.id}/preview.png`,coordinates:[[w,n],[e,n],[e,s],[w,s]]});
      m.addLayer({id:'index-raster',type:'raster',source:'index-raster',paint:{'raster-opacity':.82}},'measure-fill');
      m.fitBounds([[w,s],[e,n]],{padding:80,maxZoom:12});
    }
  },[analysis,layers,ready]);
  useEffect(()=>{
    if(!map.current||!ready)return;
    const features:GeoJSON.Feature[] = points.map(p=>({type:'Feature',properties:{},geometry:{type:'Point',coordinates:p}}));
    if(points.length>1)features.push({type:'Feature',properties:{},geometry:{type:'LineString',coordinates:points}});
    if(mode==='area'&&points.length>2)features.push({type:'Feature',properties:{},geometry:{type:'Polygon',coordinates:[[...points,points[0]]]}});
    (map.current.getSource('measure') as GeoJSONSource).setData({type:'FeatureCollection',features});
  },[points,mode,ready]);
  useEffect(()=>{
    if(query.length<2){setResults([]);return}let alive=true;
    const timer=setTimeout(()=>api<{name:string;center:[number,number]}[]>('/geocode?q='+encodeURIComponent(query)).then(r=>{if(alive)setResults(r)}).catch(()=>{if(alive)setResults([])}),350);
    return()=>{alive=false;clearTimeout(timer)};
  },[query]);
  useEffect(()=>{
    const l=layers.find(l=>l.region===region&&l.metadata.bounds);if(l?.metadata.bounds&&map.current){const [w,s,e,n]=l.metadata.bounds;map.current.fitBounds([[w,s],[e,n]],{padding:80,maxZoom:11})}
    else if(region&&map.current){const centers:Record<string,[number,number]>={'Ақмола':[70.02,51.65],'Қостанай':[63.85,53.0],'Солтүстік Қазақстан':[68.9,54.05],'Павлодар':[76.25,52.4],'Түркістан':[68.55,43.38]};if(centers[region])map.current.flyTo({center:centers[region],zoom:10})}
  },[region,layers]);
  let measure=0;if(mode==='distance')for(let i=1;i<points.length;i++)measure+=distance(points[i-1],points[i]);
  if(mode==='area'&&points.length>2)measure=area({type:'Polygon',coordinates:[[...points,points[0]]]})/10000;
  const toggleMeasure=(next:'distance'|'area')=>{setMode(mode===next?null:next);setPoints([])};
  return <div className={'map-frame '+(compact?'compact':'')}>
    <div ref={container} className="map-canvas" aria-label={t('liveMap')}/>
    <div className="map-search"><Search size={17}/><input aria-label={t('searchMap')} value={query} onChange={e=>setQuery(e.target.value)} placeholder={t('searchMap')}/>{query&&<button className="icon-btn" onClick={()=>setQuery('')} aria-label={t('clear')}><X size={16}/></button>}
      {query.length>1&&<div className="search-results">{results.length?results.map((r,i)=><button key={i} onClick={()=>{map.current?.flyTo({center:r.center,zoom:11});setQuery('')}}><MapPin size={15}/>{r.name}</button>):<span>{t('noResults')}</span>}</div>}
    </div>
    <div className="map-tools">
      <button className={'map-tool '+(panel?'selected':'')} title={t('layers')} aria-label={t('layers')} onClick={()=>setPanel(!panel)}><Layers size={19}/></button>
      <button className="map-tool" title={t('fit')} aria-label={t('fit')} onClick={()=>map.current?.fitBounds([[46,40.4],[87.5,55.5]],{padding:40})}><LocateFixed size={19}/></button>
      <button className={'map-tool '+(mode==='distance'?'selected':'')} title={t('measure')} aria-label={t('measure')} onClick={()=>toggleMeasure('distance')}><Ruler size={19}/></button>
      <button className={'map-tool '+(mode==='area'?'selected':'')} title={t('measureArea')} aria-label={t('measureArea')} onClick={()=>toggleMeasure('area')}><SquareDashed size={19}/></button>
      {compact&&<button className="map-tool" aria-label={t('openMap')} onClick={onExpand}><Maximize2 size={18}/></button>}
    </div>
    {panel&&<div className="layer-panel"><div className="panel-title"><strong>{t('layers')}</strong><span className="count">{layers.filter(l=>l.kind==='VEC').length}</span><button className="icon-btn" onClick={()=>setPanel(false)} aria-label={t('close')}><X size={16}/></button></div><div className="layer-list">{layers.filter(l=>l.kind==='VEC').map(l=><label className="layer-toggle" key={l.id}><input type="checkbox" checked={visible[l.id]!==false} onChange={e=>setVisible({...visible,[l.id]:e.target.checked})}/><span><b>{l.region}</b><small>{l.feature_count} {t('fields').toLowerCase()}</small></span></label>)}</div><label className="opacity"><span>{t('opacity')} <b>{Math.round(opacity*100)}%</b></span><input aria-label={t('opacity')} type="range" min="0" max="1" step=".05" value={opacity} onChange={e=>setOpacity(+e.target.value)}/></label><label className="basemap-select">{t('basemap')}<select value={basemap} onChange={e=>setBasemap(e.target.value as 'light'|'terrain')}><option value="light">{t('light')}</option><option value="terrain">{t('terrain')}</option></select></label></div>}
    {selected&&!mode&&<div className="field-popup"><button className="icon-btn close-popup" aria-label={t('close')} onClick={()=>setSelected(null)}><X size={16}/></button><span className="eyebrow">{t('selected')}</span><h3>{selected.name||t('fields')}</h3>{selected.demo&&<span className="tag amber">{t('demo')}</span>}<dl><div><dt>{t('area')}</dt><dd>{fmt(Number(selected.area_ha||0),lang,1)} {t('ha')}</dd></div><div><dt>{t('crop')}</dt><dd>{selected.crop||'—'}</dd></div><div><dt>NDVI</dt><dd className="green">{selected.ndvi??'—'}</dd></div><div><dt>{t('landClass')}</dt><dd>{selected.land_class}</dd></div></dl></div>}
    {mode&&<div className="measure-banner"><Ruler size={17}/><span>{points.length<2?t('measureHint'):`${fmt(measure,lang,2)} ${mode==='area'?t('ha'):'km'}`}</span><button className="icon-btn" aria-label={t('clear')} onClick={()=>setPoints([])}><Trash2 size={16}/></button><button className="icon-btn" aria-label={t('close')} onClick={()=>{setMode(null);setPoints([])}}><X size={16}/></button></div>}
    {(tileError||dataError)&&<div className="map-warning">{dataError||t('mapError')}</div>}
    <div className="map-legend"><b>{analysis?.index||'NDVI'}</b><div className="legend-gradient"/><div className="legend-values"><span>−1.0</span><span>0.0</span><span>+1.0</span></div><small>{t('legendNote')}</small></div>
    <div className="map-coordinate">EPSG:4326 <span>{position}</span></div>
    {analysis&&<div className="raster-caption">{analysis.index} · {analysis.statistics.acquired_at}<ChevronDown size={14}/></div>}
  </div>
}
