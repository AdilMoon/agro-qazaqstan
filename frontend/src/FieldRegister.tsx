import {useEffect, useState} from 'react';
import {ArrowUpRight, ChevronLeft, ChevronRight, Download, Leaf, Search, SlidersHorizontal, X} from 'lucide-react';
import {api, download} from './api';
import type {Lang} from './i18n';
import type {FarmField, PageResult} from './farmTypes';
import {farmT} from './farmI18n';
import {Parcel} from './Parcel';
import './fieldRegister.css';

type RegisterPage = PageResult<FarmField> & {area_ha:number; counts:Record<string,number>; regions:string[]};
const crops = ['wheat','barley','corn','sunflower','rapeseed','rice','cotton','alfalfa','pasture','fallow','other'];
const phrases:Record<string,[string,string,string]> = {
  title:['Алқаптар тізілімі','Реестр полей','Field register'],
  subtitle:['Маусымды жоспарлап, қажетті алқаптарды табыңыз.','Находите нужные поля и планируйте сезон.','Find the right fields and plan the season.'],
  region:['Өңір','Регион','Region'],
  allRegions:['Барлық өңірлер','Все регионы','All regions'],
  allCrops:['Барлық дақылдар','Все культуры','All crops'],
  status:['Маусым күйі','Состояние сезона','Season status'],
  allStatuses:['Барлық күйлер','Все состояния','All statuses'],
  no_season:['Маусым ашылмаған','Без сезона','No season'],
  sort:['Сұрыптау','Сортировка','Sort by'],
  name:['Атауы бойынша','По названию','Name'],
  area_desc:['Үлкен алқаптар алдымен','Сначала большие поля','Largest first'],
  area_asc:['Шағын алқаптар алдымен','Сначала небольшие поля','Smallest first'],
  found:['Табылған алқаптар','Найдено полей','Matching fields'],
  area:['Алқаптардың жалпы ауданы','Общая площадь полей','Total field area'],
  ready:['Маусым ашылған','Сезон заведён','Season registered'],
  export:['CSV жүктеу','Скачать CSV','Download CSV'],
  exporting:['Жүктелуде…','Выгружаем…','Exporting…'],
  exported:['CSV файлы дайын','CSV выгружен','CSV downloaded'],
  exportHint:['Барлық табылған алқаптар, 5 000 жолға дейін.','Все найденные поля, до 5 000 строк.','All matching fields, up to 5,000 rows.'],
  limit:['Экспорт үшін сүзгілерді нақтылаңыз: ең көбі 5 000 алқап.','Уточните фильтры для экспорта: максимум 5 000 полей.','Narrow the filters to export at most 5,000 fields.'],
  reset:['Сүзгілерді тазарту','Сбросить фильтры','Reset filters'],
  empty:['Алқаптар табылмады','Поля не найдены','No fields found'],
  emptyHint:['Іздеу шарттарын өзгертіңіз немесе сүзгілерді тазалаңыз.','Измените условия поиска или сбросьте фильтры.','Try a different search or reset the filters.'],
  scope:['Көрсеткіштер таңдалған сүзгілерге сәйкес барлық беттерді қамтиды. Аудан — алқап шекарасы бойынша.','Показатели учитывают все страницы с выбранными фильтрами. Площадь — по границам полей.','Totals cover every page matching these filters. Area is based on field boundaries.'],
};

export default function FieldRegister({year,lang,revision,hidden,onOpen}:{
  year:number;lang:Lang;revision:number;hidden:boolean;onOpen:(field:FarmField)=>void;
}){
  const t=farmT(lang), tr=(key:string)=>phrases[key]?.[lang==='kk'?0:lang==='ru'?1:2]??t(key);
  const locale=lang==='kk'?'kk-KZ':lang==='ru'?'ru-RU':'en-GB';
  const number=(value:number)=>value.toLocaleString(locale,{maximumFractionDigits:2});
  const [q,setQ]=useState(''),[region,setRegion]=useState(''),[crop,setCrop]=useState(''),[status,setStatus]=useState(''),[sort,setSort]=useState('name');
  const [offset,setOffset]=useState(0),[page,setPage]=useState<RegisterPage|null>(null),[regions,setRegions]=useState<string[]>([]);
  const [loading,setLoading]=useState(true),[error,setError]=useState(''),[retry,setRetry]=useState(0);
  const [exporting,setExporting]=useState(false),[exportMessage,setExportMessage]=useState('');
  const params=new URLSearchParams({year:String(year),q,sort});
  if(region)params.set('region',region);
  if(crop)params.set('crop',crop);
  if(status)params.set('status',status);
  const filterKey=params.toString();
  const filtered=!!(q||region||crop||status);
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);setError('');setExportMessage('');setPage(null);
    const timer=setTimeout(()=>{
      api<RegisterPage>('/agronomy/fields?'+filterKey+'&offset='+offset+'&limit=24',{signal:controller.signal})
        .then(value=>{
          if(controller.signal.aborted)return;
          const lastOffset=Math.max(0,Math.floor((value.total-1)/24)*24);
          // A changed season can remove the last item from the current filtered page.
          if(offset>lastOffset){setOffset(lastOffset);return}
          setPage(value);setRegions(value.regions);
        })
        .catch(e=>{if(!controller.signal.aborted)setError((e as Error).message)})
        .finally(()=>{if(!controller.signal.aborted)setLoading(false)});
    },200);
    return()=>{controller.abort();clearTimeout(timer)};
  },[filterKey,offset,revision,retry]);
  function reset(){setQ('');setRegion('');setCrop('');setStatus('');setSort('name');setOffset(0)}
  async function exportCsv(){
    setExporting(true);setError('');setExportMessage('');
    try{await download('/agronomy/fields/export?'+filterKey);setExportMessage(tr('exported'))}
    catch(e){setError((e as Error).message)}
    finally{setExporting(false)}
  }
  return <section className="field-register" hidden={hidden} aria-label={tr('title')}>
    <div className="register-heading">
      <div><span className="eyebrow">AGRO / {year}</span><h2>{tr('title')}</h2><p>{tr('subtitle')}</p></div>
      <div className="register-export">
        <button className="btn" onClick={exportCsv} disabled={loading||exporting||!page?.total||page.total>5000}><Download size={16}/>{tr(exporting?'exporting':'export')}</button>
        <small>{tr(page&&page.total>5000?'limit':'exportHint')}</small>
      </div>
    </div>
    <div className="register-filters">
      <label className="register-search"><span><Search size={14}/>{t('search')}</span><input value={q} placeholder={t('search')} maxLength={150} onChange={e=>{setQ(e.target.value);setOffset(0)}}/></label>
      <label><span>{tr('region')}</span><select value={region} onChange={e=>{setRegion(e.target.value);setOffset(0)}}><option value="">{tr('allRegions')}</option>{regions.filter(Boolean).map(r=><option key={r}>{r}</option>)}</select></label>
      <label><span>{t('crop')}</span><select value={crop} onChange={e=>{setCrop(e.target.value);setOffset(0)}}><option value="">{tr('allCrops')}</option>{crops.map(c=><option key={c} value={c}>{t(c)}</option>)}</select></label>
      <label><span>{tr('status')}</span><select value={status} onChange={e=>{setStatus(e.target.value);setOffset(0)}}><option value="">{tr('allStatuses')}</option>{['no_season','planned','active','harvested','closed'].map(s=><option key={s} value={s}>{tr(s)}</option>)}</select></label>
      <label><span><SlidersHorizontal size={14}/>{tr('sort')}</span><select value={sort} onChange={e=>{setSort(e.target.value);setOffset(0)}}>{['name','area_desc','area_asc'].map(s=><option key={s} value={s}>{tr(s)}</option>)}</select></label>
      {(filtered||sort!=='name')&&<button className="text-btn register-reset" onClick={reset}><X size={14}/>{tr('reset')}</button>}
    </div>
    {error&&<div className="error-banner" role="alert">{error}<button className="text-btn" onClick={()=>setRetry(v=>v+1)}>{t('retry')}</button></div>}
    <div className="register-stats" aria-live="polite" aria-busy={loading}>
      {[
        [tr('found'),page?number(page.total):'—'],
        [tr('area'),page?number(page.area_ha)+' '+t('ha'):'—'],
        [tr('ready'),page?number(page.total-page.counts.no_season):'—'],
        [tr('no_season'),page?number(page.counts.no_season):'—'],
      ].map(([label,value])=><div key={label}><span>{label}</span><strong>{value}</strong></div>)}
    </div>
    <p className="register-note">{tr('scope')}</p>
    {exportMessage&&<p className="register-note" role="status">{exportMessage}</p>}
    {loading?<div className="field-grid register-skeleton" role="status" aria-label={t('loading')}>{[0,1,2].map(n=><div key={n}><i/><span/><span/></div>)}</div>:
      page?.items.length?<div className="field-grid">{page.items.map((f,i)=><button key={f.id} className="field-card" onClick={()=>onOpen(f)}>
        <div className={'field-visual tone-'+i%3}><Parcel geometry={f.geometry}/><span className="field-number">{String(offset+i+1).padStart(2,'0')}</span><span className="field-area">{number(f.area_ha)} {t('ha')}</span></div>
        <div className="field-content"><small>{f.region}{f.demo?' · DEMO':''}</small><h3>{f.name}<ArrowUpRight size={18}/></h3><p>{f.season?t(f.season.crop):tr('no_season')}</p>
          <div className="field-footer">{f.season?<span className={'farm-status '+f.season.status}><i/>{t(f.season.status)}</span>:<span className="muted">{year}</span>}<span>{t('open')} →</span></div>
        </div>
      </button>)}</div>:
      !error&&<div className="card farm-empty"><Leaf size={36}/><h3>{filtered?tr('empty'):t('empty')}</h3><p>{filtered?tr('emptyHint'):t('emptyHint')}</p>{filtered&&<button className="btn" onClick={reset}>{tr('reset')}</button>}</div>}
    {!!page&&page.total>24&&<nav className="farm-pagination" aria-label={tr('title')}>
      <button className="btn" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-24))}><ChevronLeft size={15}/>{t('prev')}</button>
      <span>{offset+1}–{Math.min(offset+24,page.total)} / {page.total}</span>
      <button className="btn" disabled={offset+24>=page.total} onClick={()=>setOffset(n=>n+24)}>{t('next')}<ChevronRight size={15}/></button>
    </nav>}
  </section>;
}
