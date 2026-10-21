import {useEffect,useRef,useState} from 'react';
import type {FormEvent} from 'react';
import {ArrowUpRight,CalendarClock,ChevronLeft,ChevronRight,MapPin,RefreshCw,Search,ShieldAlert,X} from 'lucide-react';
import {api,ApiError,post} from './api';
import type {Lang} from './i18n';
import {monitorT} from './monitorI18n';
import './monitor.css';

type Issue={id:string;code:string;message:string;severity:string;status:string;revision:number;assignee_id:string|null;due_date:string|null;overdue:boolean;has_inspection:boolean;layer_id:string;layer_name:string;analysis_id:string;index:string;created_at:string;acquired_at:string|null;mean:number|null;low_percent:number|null;low_threshold:number|null;demo:boolean;can_edit:boolean};
type Detail=Issue & {assignees:{id:string;name:string}[];events:{id:string;actor:string;action:string;comment:string;created_at:string;details:{before?:{status?:string};status?:string}}[];work:{id:string;code:string;title:string;status:string;planned_date:string}|null};
type IssuePage={items:Issue[];total:number;offset:number;limit:number};
const states=['new','in_progress','resolved','dismissed'];
const errorKey=(e:unknown)=>e instanceof ApiError?e.status===409?'conflict':e.status===403?'forbidden':e.status===422?'invalid':'error':'error';

function InspectionForm({item,lang,onSaved,onBusy}:{item:Detail;lang:Lang;onSaved:(item:Detail)=>void;onBusy:(busy:boolean)=>void}){
  const t=monitorT(lang);
  const [year,setYear]=useState(new Date().getFullYear()),[seasons,setSeasons]=useState<{id:string;name:string;code:string}[]>([]),[seasonId,setSeasonId]=useState('');
  const [loading,setLoading]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[retry,setRetry]=useState(0);
  const validYear=Number.isInteger(year)&&year>=1950&&year<=2100;
  useEffect(()=>{
    const controller=new AbortController();setSeasons([]);setSeasonId('');setError('');if(!validYear)return;
    setLoading(true);
    api<typeof seasons>('/monitoring/issues/'+item.id+'/seasons?year='+year,{signal:controller.signal})
      .then(value=>{if(!controller.signal.aborted)setSeasons(value)})
      .catch(e=>{if(e.name!=='AbortError')setError(errorKey(e))}).finally(()=>{if(!controller.signal.aborted)setLoading(false)});
    return()=>controller.abort();
  },[item.id,year,validYear,retry]);
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();const f=new FormData(e.currentTarget);setBusy(true);onBusy(true);setError('');
    try{onSaved(await post<Detail>('/monitoring/issues/'+item.id+'/inspection',{expected_revision:item.revision,season_id:seasonId,title:f.get('title'),planned_date:f.get('date'),comment:f.get('comment')}))}
    catch(e){if((e as Error).name!=='AbortError')setError(errorKey(e))}finally{setBusy(false);onBusy(false)}
  }
  return <form className="monitor-inspection-form" onSubmit={submit}><h3>{t('inspection')}</h3><p>{t('inspectHint')}</p>
    <div className="monitor-form-row"><label>{t('year')}<input type="number" min={1950} max={2100} value={year||''} onChange={e=>setYear(Number(e.target.value))} required/></label><label>{t('season')}<select value={seasonId} onChange={e=>setSeasonId(e.target.value)} required disabled={loading}><option value="">{t(loading?'loading':'choose')}</option>{seasons.map(s=><option key={s.id} value={s.id}>{s.name} · {s.code}</option>)}</select></label></div>
    {!loading&&!error&&validYear&&!seasons.length&&<p role="status">{t('noSeasons')}</p>}
    <label>{t('title')}<input name="title" defaultValue={(t('inspection')+' · '+item.layer_name).slice(0,150)} minLength={2} maxLength={150} required/></label>
    <label>{t('date')}<input type="date" name="date" defaultValue={item.due_date||new Date().toISOString().slice(0,10)} required/></label>
    <label>{t('comment')}<textarea name="comment" minLength={3} maxLength={2000} required/></label>
    {error&&<div className="inline-error" role="alert">{t(error)} <button type="button" className="text-btn" onClick={()=>setRetry(x=>x+1)}>{t('refresh')}</button></div>}
    <button className="btn primary" disabled={busy||loading||!seasonId||!validYear}>{t(busy?'loading':'createInspection')}</button>
  </form>;
}

function IssueDetails({id,lang,onClose,onChanged,onMap,onWork}:{id:string;lang:Lang;onClose:()=>void;onChanged:()=>void;onMap:(analysisId:string)=>void;onWork:()=>void}){
  const t=monitorT(lang),ref=useRef<HTMLDialogElement>(null),[item,setItem]=useState<Detail|null>(null),[error,setError]=useState(''),[retry,setRetry]=useState(0),[busy,setBusy]=useState(false),[saved,setSaved]=useState(false),[inspect,setInspect]=useState(false);
  useEffect(()=>{const el=ref.current,previous=document.body.style.overflow;document.body.style.overflow='hidden';el?.showModal();return()=>{el?.close();document.body.style.overflow=previous}},[]);
  useEffect(()=>{
    const controller=new AbortController();setError('');setItem(null);setSaved(false);setInspect(false);
    api<Detail>('/monitoring/issues/'+id,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted)setItem(value)}).catch(e=>{if(e.name!=='AbortError')setError(errorKey(e))});
    return()=>controller.abort();
  },[id,retry]);
  function changed(value:Detail){setItem(value);setSaved(true);setInspect(false);onChanged()}
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();if(!item)return;const f=new FormData(e.currentTarget);setError('');setBusy(true);setSaved(false);
    try{changed(await api<Detail>('/monitoring/issues/'+id,{method:'PATCH',body:JSON.stringify({expected_revision:item.revision,status:f.get('status'),assignee_id:f.get('assignee')||null,due_date:f.get('due')||null,comment:f.get('comment')})}))}
    catch(e){if((e as Error).name!=='AbortError')setError(errorKey(e))}finally{setBusy(false)}
  }
  const fmt=(v:number|null)=>v==null?'—':v.toLocaleString(lang==='kk'?'kk-KZ':lang==='ru'?'ru-RU':'en-GB',{maximumFractionDigits:3});
  return <dialog ref={ref} className="dialog monitor-dialog" aria-labelledby="monitor-dialog-title" onCancel={e=>{if(busy)e.preventDefault();else onClose()}}>
    <div className="dialog-head"><h2 id="monitor-dialog-title">{t('details')}</h2><button className="icon-btn" disabled={busy} aria-label={t('close')} onClick={onClose}><X size={20}/></button></div>
    {error&&<div className="inline-error" role="alert">{t(error)} <button className="text-btn" disabled={busy} onClick={()=>setRetry(x=>x+1)}>{t('refresh')}</button></div>}
    {!item&&!error?<p role="status">{t('loading')}</p>:item&&<>
      <div className="monitor-detail-heading"><span className={'monitor-priority '+item.severity}>{t(item.severity)}</span>{item.demo&&<span className="tag amber">{t('demo')}</span>}<small>{item.code}</small><h3>{item.layer_name}</h3><p>{item.message}</p></div>
      <p className="monitor-disclaimer">{t('caveat')}</p>
      <div className="monitor-observation">{[['mean',fmt(item.mean)],['threshold',fmt(item.low_threshold)],['lowPercent',fmt(item.low_percent)+(item.low_percent==null?'':'%')],['acquired',item.acquired_at||'—']].map(([label,value])=><div key={label}><span>{t(label)}</span><b>{value}</b></div>)}</div>
      <button className="btn small" disabled={busy} onClick={()=>onMap(item.analysis_id)}><MapPin size={15}/>{t('map')} · {item.index}</button>
      {item.can_edit?<form key={item.revision} className="monitor-edit-form" onSubmit={submit}>
        <div className="monitor-form-row"><label>{t('status')}<select name="status" defaultValue={item.status}>{states.map(s=><option key={s} value={s}>{t(s)}</option>)}</select></label><label>{t('assigned')}<select name="assignee" defaultValue={item.assignee_id||''}><option value="">{t('unassigned')}</option>{item.assignee_id&&!item.assignees.some(p=>p.id===item.assignee_id)&&<option value={item.assignee_id} disabled>{t('unavailableAssignee')}</option>}{item.assignees.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label></div>
        <label>{t('due')}<input name="due" type="date" defaultValue={item.due_date||''}/></label><label>{t('comment')}<textarea name="comment" minLength={3} maxLength={2000} required/></label>
        <button className="btn primary" disabled={busy}>{t(busy?'loading':'save')}</button>
      </form>:<p>{t('status')}: {t(item.status)}</p>}
      {saved&&<p role="status" className="monitor-saved">{t('saved')}</p>}
      {item.has_inspection?<section className="monitor-linked-work"><CalendarClock size={20}/><div><h4>{t('inspection')}</h4>{item.work?<><b>{item.work.title}</b><p>{item.work.code} · {item.work.planned_date} · {t(item.work.status)}</p><button className="text-btn" disabled={busy} onClick={onWork}>{t('work')}<ArrowUpRight size={15}/></button></>:<p>{t('linkedHidden')}</p>}</div></section>:item.can_edit&&['new','in_progress'].includes(item.status)&&(inspect?<InspectionForm item={item} lang={lang} onSaved={changed} onBusy={setBusy}/>:<button className="btn monitor-inspect-button" disabled={busy} onClick={()=>setInspect(true)}><CalendarClock size={17}/>{t('createInspection')}</button>)}
      <section className="monitor-history"><h3>{t('history')}</h3><p>{t('historyHint')}</p>{!item.events.length&&<p>{t('noHistory')}</p>}<ol>{item.events.map(e=><li key={e.id}><span className="monitor-history-dot"/><div><b>{t(e.action)}</b><small>{e.actor} · {e.created_at.slice(0,16).replace('T',' ')} UTC</small>{e.details.status&&<span>{e.details.before?.status?t(e.details.before.status)+' → ':''}{t(e.details.status)}</span>}<p>{e.comment}</p></div></li>)}</ol></section>
    </>}
  </dialog>;
}

export default function MonitoringCenter({lang,onMap,onWork}:{lang:Lang;onMap:(analysisId:string)=>void;onWork:()=>void}){
  const t=monitorT(lang),[status,setStatus]=useState('open'),[severity,setSeverity]=useState(''),[q,setQ]=useState(''),[mine,setMine]=useState(false),[overdue,setOverdue]=useState(false),[offset,setOffset]=useState(0);
  const [data,setData]=useState<IssuePage|null>(null),[error,setError]=useState(false),[loading,setLoading]=useState(true),[retry,setRetry]=useState(0),[selected,setSelected]=useState<string|null>(null);
  const params=new URLSearchParams({status,q,mine:String(mine),overdue:String(overdue),offset:String(offset),limit:'20'});if(severity)params.set('severity',severity);
  const query=params.toString();
  useEffect(()=>{
    const controller=new AbortController();setLoading(true);setError(false);setData(null);
    const timer=setTimeout(()=>api<IssuePage>('/monitoring/issues?'+query,{signal:controller.signal}).then(value=>{
      if(controller.signal.aborted)return;
      const last=Math.max(0,Math.floor((value.total-1)/20)*20);if(offset>last){setOffset(last);return}setData(value);
    }).catch(e=>{if(e.name!=='AbortError')setError(true)}).finally(()=>{if(!controller.signal.aborted)setLoading(false)}),200);
    return()=>{clearTimeout(timer);controller.abort()};
  },[query,retry,offset]);
  const reset=()=>{setQ('');setStatus('open');setSeverity('');setMine(false);setOverdue(false);setOffset(0)};
  return <section className="monitor-center">
    <div className="monitor-hero"><span className="monitor-eyebrow">{t('workflow')}</span><h2>{t('intro')}</h2><p>{t('scope')}</p><small><ShieldAlert size={15}/>{t('caveat')}</small></div>
    <div className="card monitor-board"><div className="monitor-filters">
      <label className="monitor-search"><span>{t('search')}</span><div><Search size={16}/><input type="search" maxLength={150} value={q} onChange={e=>{setQ(e.target.value);setOffset(0)}}/></div></label>
      <label>{t('status')}<select value={status} onChange={e=>{setStatus(e.target.value);setOffset(0)}}>{['open','all',...states].map(s=><option key={s} value={s}>{t(s)}</option>)}</select></label>
      <label>{t('priority')}<select value={severity} onChange={e=>{setSeverity(e.target.value);setOffset(0)}}><option value="">{t('all')}</option>{['high','medium','low'].map(s=><option key={s} value={s}>{t(s)}</option>)}</select></label>
    </div><div className="monitor-toolbar"><div><label><input type="checkbox" checked={mine} onChange={e=>{setMine(e.target.checked);setOffset(0)}}/>{t('mine')}</label><label><input type="checkbox" checked={overdue} onChange={e=>{setOverdue(e.target.checked);setOffset(0)}}/>{t('onlyOverdue')}</label></div><button className="btn small" onClick={reset}>{t('reset')}</button><button className="icon-btn" aria-label={t('refresh')} disabled={loading} onClick={()=>setRetry(x=>x+1)}><RefreshCw size={17}/></button></div>
      {error?<div className="monitor-empty" role="alert">{t('error')}<button className="btn" onClick={()=>setRetry(x=>x+1)}>{t('retry')}</button></div>:loading?<div className="monitor-empty" role="status">{t('loading')}</div>:!data?.total?<div className="monitor-empty"><ShieldAlert size={32}/><h3>{t('empty')}</h3><p>{t('emptyHint')}</p></div>:<div className="monitor-list">{data.items.map(item=><button className="monitor-row" key={item.id} onClick={()=>setSelected(item.id)}>
        <span className={'monitor-signal-icon '+item.severity}><ShieldAlert size={22}/></span><div className="monitor-row-main"><small>{item.index} · {item.code}{item.demo?' · '+t('demo'):''}</small><h3>{item.layer_name}</h3><p>{item.message}</p><span className="monitor-row-meta">{item.acquired_at||item.created_at.slice(0,10)} · {t('priority')}: {t(item.severity)}{item.due_date?' · '+t('due')+': '+item.due_date:''}</span></div><div className="monitor-row-state"><span className={'monitor-status '+item.status}>{t(item.status)}</span>{item.overdue&&<small>{t('onlyOverdue')}</small>}<ArrowUpRight size={18}/></div>
      </button>)}</div>}
      {data&&data.total>0&&<div className="monitor-pagination"><span>{offset+1}–{Math.min(offset+20,data.total)} / {data.total}</span><div><button className="btn small" aria-label={t('previous')} disabled={!offset} onClick={()=>setOffset(n=>n-20)}><ChevronLeft size={16}/></button><button className="btn small" aria-label={t('next')} disabled={offset+20>=data.total} onClick={()=>setOffset(n=>n+20)}><ChevronRight size={16}/></button></div></div>}
    </div>
    {selected&&<IssueDetails id={selected} lang={lang} onClose={()=>setSelected(null)} onChanged={()=>setRetry(x=>x+1)} onMap={onMap} onWork={onWork}/>}
  </section>;
}
