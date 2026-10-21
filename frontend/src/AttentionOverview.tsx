import {useEffect,useState} from 'react';
import {ArrowUpRight,CalendarClock,ChartNoAxesCombined,Satellite,ShieldAlert} from 'lucide-react';
import {api} from './api';
import type {Lang} from './i18n';
import {monitorT} from './monitorI18n';
import './monitor.css';
export type AttentionSummary={open:number;high:number;mine:number;overdue:number;overdue_work:number;failed_jobs:number;latest_acquired_at:string|null;as_of:string};
export default function AttentionOverview({lang,onMonitor,onWork,onAnalysis}:{lang:Lang;onMonitor:()=>void;onWork:()=>void;onAnalysis:()=>void}){
  const t=monitorT(lang),[data,setData]=useState<AttentionSummary|null>(null),[error,setError]=useState(false),[retry,setRetry]=useState(0);
  useEffect(()=>{const controller=new AbortController();setError(false);api<AttentionSummary>('/monitoring/summary',{signal:controller.signal}).then(setData).catch(e=>{if(e.name!=='AbortError')setError(true)});return()=>controller.abort()},[retry]);
  return <section className="attention-overview" aria-label={t('attention')}><div className="attention-heading"><div><span className="monitor-eyebrow">{t('brief')}</span><h2>{t('attention')}</h2><p>{t('scope')}</p></div><button className="btn" onClick={onMonitor}>{t('monitor')}<ArrowUpRight size={16}/></button></div>
    {error?<p role="alert">{t('error')} <button className="text-btn" onClick={()=>setRetry(x=>x+1)}>{t('retry')}</button></p>:<div className="attention-grid">
      <button onClick={onMonitor}><ShieldAlert size={21}/><span>{t('open')}<strong>{data?.open??'—'}</strong><small>{t('high')}: {data?.high??'—'} · {t('overdue')}: {data?.overdue??'—'}</small></span><ArrowUpRight size={16}/></button>
      <button onClick={onWork}><CalendarClock size={21}/><span>{t('overdue_work')}<strong>{data?.overdue_work??'—'}</strong><small>{t('work')}</small></span><ArrowUpRight size={16}/></button>
      <button onClick={onAnalysis}><ChartNoAxesCombined size={21}/><span>{t('failed_jobs')}<strong>{data?.failed_jobs??'—'}</strong></span><ArrowUpRight size={16}/></button>
      <div className="attention-freshness"><Satellite size={21}/><span>{t('latest')}<strong>{data?.latest_acquired_at??'—'}</strong><small>{t('freshness')}</small></span></div>
    </div>}
  </section>;
}
