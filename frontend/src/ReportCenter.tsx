import {useEffect,useRef,useState} from 'react';
import {ArrowUpRight,CheckCircle2,ChevronLeft,ChevronRight,Download,FileSpreadsheet,FileText,FolderOpen,Layers,RefreshCw,Search,ShieldAlert,TriangleAlert,X} from 'lucide-react';
import {api,download} from './api';
import type {Lang} from './i18n';
import {reportT} from './reportI18n';
import './reportCenter.css';

type ReportItem={id:string;code:string;title:string;format:'pdf'|'xlsx';created_at:string;layer_count:number;status:'ready'|'missing'|'restricted';size_bytes:number|null};
type ReportDetail=ReportItem & {restricted_sources:number;sources:{id:string;name:string;code:string;kind:string;region:string;demo:boolean}[]};
type Archive={items:ReportItem[];total:number;counts:Record<string,number>;offset:number;limit:number};
const limit=12;
const utcDate=(value:string)=>value.slice(0,16).replace('T',' ');
function size(value:number|null,lang:Lang){
  if(value===null)return '—';
  const locale=lang==='kk'?'kk-KZ':lang==='ru'?'ru-RU':'en-GB';
  return new Intl.NumberFormat(locale,{style:'unit',unit:value<1048576?'kilobyte':'megabyte',maximumFractionDigits:1}).format(value/(value<1048576?1024:1048576));
}
function Availability({item,lang}:{item:ReportItem;lang:Lang}){
  const Icon=item.status==='ready'?CheckCircle2:item.status==='restricted'?ShieldAlert:TriangleAlert;
  return <span className={'report-status '+item.status}><Icon size={14}/>{reportT(lang)(item.status)}</span>;
}

function ReportDetails({id,lang,onClose,onDownload,downloading,revision,notice,downloadError}:{id:string;lang:Lang;onClose:()=>void;onDownload:(item:ReportItem)=>void;downloading:string|null;revision:number;notice:string;downloadError:boolean}){
  const t=reportT(lang),ref=useRef<HTMLDialogElement>(null);
  const [item,setItem]=useState<ReportDetail|null>(null),[error,setError]=useState(false),[retry,setRetry]=useState(0);
  useEffect(()=>{const node=ref.current;node?.showModal();return()=>node?.close()},[]);
  useEffect(()=>{
    const controller=new AbortController();setError(false);setItem(null);
    api<ReportDetail>('/report-center/'+id,{signal:controller.signal})
      .then(value=>{if(!controller.signal.aborted)setItem(value)})
      .catch(e=>{if(e.name!=='AbortError')setError(true)});
    return()=>controller.abort();
  },[id,retry,revision]);
  return <dialog ref={ref} className="dialog report-detail" aria-labelledby="report-detail-title" onCancel={onClose} onClick={e=>{if(e.target===ref.current)onClose()}}>
    <div className="dialog-head"><h2 id="report-detail-title">{t('composition')}</h2><button type="button" className="icon-btn" aria-label={t('close')} onClick={onClose}><X size={20}/></button></div>
    {error?<div role="alert" className="report-feedback"><p>{t('failed')}</p><button className="btn" onClick={()=>setRetry(x=>x+1)}>{t('retry')}</button></div>:!item?<p role="status">{t('loading')}</p>:<>
      <div className="report-detail-title"><span className={'report-file '+item.format}>{item.format==='pdf'?<FileText/>:<FileSpreadsheet/>}</span><div><small>{item.code}</small><h3>{item.title}</h3></div></div>
      <Availability item={item} lang={lang}/>
      {item.status!=='ready'&&<p className="report-warning">{t(item.status+'Hint')}</p>}
      <dl className="report-facts"><div><dt>{t('created')}</dt><dd>{utcDate(item.created_at)}</dd></div><div><dt>{t('size')}</dt><dd>{size(item.size_bytes,lang)}</dd></div><div><dt>{t('format')}</dt><dd>{item.format.toUpperCase()}</dd></div></dl>
      <h4>{t('sources')} · {item.layer_count}</h4><p className="report-source-note">{t('sourceHint')}</p>
      <ul className="report-source-list">{item.sources.map(source=><li key={source.id}><Layers size={18}/><div><b>{source.name}</b><small>{source.code} · {t(source.kind)}{source.region?' · '+source.region:''}</small>{source.demo&&<span className="tag neutral">{t('demo')}</span>}</div></li>)}</ul>
      {!!item.restricted_sources&&<p className="report-warning">{t('unavailable')}: {item.restricted_sources}</p>}
      {notice&&<p className={downloadError?'report-warning':'report-notice'} role={downloadError?'alert':'status'}>{t(notice)}</p>}
      <div className="dialog-actions"><button className="btn" onClick={onClose}>{t('close')}</button><button className="btn primary" disabled={item.status!=='ready'||!!downloading} onClick={()=>onDownload(item)}><Download size={16}/>{t(downloading===item.id?'downloading':'download')}</button></div>
    </>}
  </dialog>;
}

export default function ReportCenter({lang,revision}:{lang:Lang;revision:number}){
  const t=reportT(lang);
  const [q,setQ]=useState(''),[format,setFormat]=useState(''),[from,setFrom]=useState(''),[to,setTo]=useState(''),[sort,setSort]=useState('newest');
  const [offset,setOffset]=useState(0),[data,setData]=useState<Archive|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(false),[retry,setRetry]=useState(0);
  const [selected,setSelected]=useState<string|null>(null),[downloading,setDownloading]=useState<string|null>(null),[notice,setNotice]=useState(''),[downloadError,setDownloadError]=useState(false);
  const alive=useRef(true);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[]);
  useEffect(()=>{if(!notice||downloadError)return;const timer=setTimeout(()=>setNotice(''),5000);return()=>clearTimeout(timer)},[notice,downloadError]);
  const params=new URLSearchParams({q,sort,offset:String(offset),limit:String(limit)});
  if(format)params.set('format',format);
  if(from)params.set('date_from',from);
  if(to)params.set('date_to',to);
  const query=params.toString(),invalidDates=!!from&&!!to&&from>to,filtered=!!(q||format||from||to);
  useEffect(()=>{
    const controller=new AbortController();setData(null);setError(false);setLoading(!invalidDates);
    if(invalidDates)return()=>controller.abort();
    const timer=setTimeout(()=>{
      api<Archive>('/report-center?'+query,{signal:controller.signal}).then(value=>{
        if(controller.signal.aborted)return;
        const last=Math.max(0,Math.floor((value.total-1)/limit)*limit);
        if(offset>last){setOffset(last);return}
        setData(value);
      }).catch(e=>{if(e.name!=='AbortError')setError(true)}).finally(()=>{if(!controller.signal.aborted)setLoading(false)});
    },200);
    return()=>{clearTimeout(timer);controller.abort()};
  },[query,offset,invalidDates,revision,retry]);
  function filter(setter:(value:string)=>void,value:string){setter(value);setOffset(0)}
  function reset(){setQ('');setFormat('');setFrom('');setTo('');setSort('newest');setOffset(0)}
  async function save(item:ReportItem){
    setDownloading(item.id);setNotice('');setDownloadError(false);
    try{await download('/reports/'+item.id+'/download');if(alive.current)setNotice('downloaded')}
    catch(e){if(alive.current&&(e as Error).name!=='AbortError'){setNotice('downloadFailed');setDownloadError(true);setRetry(x=>x+1)}}
    finally{if(alive.current)setDownloading(null)}
  }
  return <div className="report-center">
    <section className="report-hero" aria-label={t('title')}><div className="report-hero-copy"><span className="report-kicker"><FolderOpen size={16}/>{t('title')}</span><h2>{t('intro')}</h2><p>{t('scope')}</p></div><div className="report-hero-art" aria-hidden="true"><div className="report-paper back"><FileSpreadsheet/><span>XLSX</span></div><div className="report-paper front"><FileText/><span>PDF</span><i/><i/><i/></div></div></section>
    <div className="report-stats" aria-label={t('totalsHint')}><div><span>{t('total')}</span><strong>{data?.total??'—'}</strong><small>{t('totalsHint')}</small></div><div><span><FileText size={17}/>PDF</span><strong>{data?.counts.pdf??(data?0:'—')}</strong><small>{t('pdf')}</small></div><div><span><FileSpreadsheet size={17}/>Excel</span><strong>{data?.counts.xlsx??(data?0:'—')}</strong><small>{t('xlsx')}</small></div></div>
    <section className="card report-archive" aria-label={t('title')}>
      <div className="report-filters">
        <label className="report-search"><span>{t('search')}</span><div><Search size={17}/><input type="search" maxLength={150} value={q} onChange={e=>filter(setQ,e.target.value)} placeholder={t('search')}/></div></label>
        <label><span>{t('format')}</span><select value={format} onChange={e=>filter(setFormat,e.target.value)}><option value="">{t('all')}</option><option value="pdf">PDF</option><option value="xlsx">Excel</option></select></label>
        <label><span>{t('from')}</span><input type="date" value={from} max="9999-12-31" onChange={e=>filter(setFrom,e.target.value)}/></label>
        <label><span>{t('to')}</span><input type="date" value={to} max="9999-12-31" onChange={e=>filter(setTo,e.target.value)}/></label>
        <label><span>{t('sort')}</span><select value={sort} onChange={e=>filter(setSort,e.target.value)}><option value="newest">{t('newest')}</option><option value="oldest">{t('oldest')}</option></select></label>
      </div>
      <div className="report-toolbar"><span>{data?`${t('total')}: ${data.total}`:t('title')}</span><div>{filtered&&<button className="btn small" onClick={reset}><X size={14}/>{t('reset')}</button>}<button className="btn small" disabled={loading} onClick={()=>setRetry(x=>x+1)}><RefreshCw size={14}/>{t('refresh')}</button></div></div>
      {notice&&!selected&&<p className={downloadError?'report-warning':'report-notice'} role={downloadError?'alert':'status'}>{t(notice)}</p>}
      {invalidDates?<p className="report-feedback report-warning" role="alert">{t('invalidDates')}</p>:error?<div className="report-feedback" role="alert"><p>{t('failed')}</p><button className="btn" onClick={()=>setRetry(x=>x+1)}>{t('retry')}</button></div>:loading?<div className="report-feedback" role="status"><RefreshCw size={22} className="report-spinner"/><p>{t('loading')}</p></div>:data&&!data.total?<div className="report-empty"><FolderOpen size={36}/><h3>{t('empty')}</h3><p>{t('emptyHint')}</p>{filtered&&<button className="btn" onClick={reset}>{t('reset')}</button>}</div>:<div className="report-grid">{data?.items.map(item=><article className="report-card" key={item.id}>
        <div className="report-card-top"><span className={'report-file '+item.format}>{item.format==='pdf'?<FileText size={23}/>:<FileSpreadsheet size={23}/>}</span><span className="report-format">{item.format==='xlsx'?'EXCEL':item.format.toUpperCase()}</span></div>
        <small className="report-code">{item.code}</small><h3>{item.title}</h3><time dateTime={item.created_at+'Z'}>{utcDate(item.created_at)} UTC</time>
        <Availability item={item} lang={lang}/>
        <div className="report-card-meta"><span><Layers size={14}/>{t('sources')}: {item.layer_count}</span><span>{size(item.size_bytes,lang)}</span></div>
        <div className="report-card-actions"><button className="btn small" aria-label={t('composition')+': '+item.title} onClick={()=>setSelected(item.id)}>{t('composition')}<ArrowUpRight size={15}/></button><button className="btn small primary" aria-label={t('download')+': '+item.title} disabled={item.status!=='ready'||!!downloading} onClick={()=>save(item)}><Download size={15}/>{t(downloading===item.id?'downloading':'download')}</button></div>
      </article>)}</div>}
      {data&&data.total>0&&<nav className="report-pagination" aria-label={t('page')}><span>{offset+1}–{Math.min(offset+limit,data.total)} / {data.total}</span><div><button className="btn small" aria-label={t('previous')} disabled={offset===0} onClick={()=>setOffset(x=>Math.max(0,x-limit))}><ChevronLeft size={16}/></button><span>{t('page')} {Math.floor(offset/limit)+1} / {Math.ceil(data.total/limit)}</span><button className="btn small" aria-label={t('next')} disabled={offset+limit>=data.total} onClick={()=>setOffset(x=>x+limit)}><ChevronRight size={16}/></button></div></nav>}
    </section>
    {selected&&<ReportDetails id={selected} lang={lang} onClose={()=>setSelected(null)} onDownload={save} downloading={downloading} revision={retry} notice={notice} downloadError={downloadError}/>}
  </div>;
}
