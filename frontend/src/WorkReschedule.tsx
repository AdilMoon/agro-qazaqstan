import {useEffect,useRef,useState} from 'react';
import {ArrowRight,CalendarClock,X} from 'lucide-react';
import {api,ApiError} from './api';
import type {Lang} from './i18n';
import type {CalendarItem} from './CalendarBoard';
import {rescheduledDate} from './planning';
import {planningT} from './planningI18n';
import './workPlanning.css';

export default function WorkReschedule({items,lang,onClose,onSaved}:{
  items:CalendarItem[];lang:Lang;onClose:()=>void;onSaved:(count:number)=>void;
}){
  const t=planningT(lang),ref=useRef<HTMLDialogElement>(null);
  const [days,setDays]=useState('7'),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const next=items.map(item=>rescheduledDate(item.planned_date,Number(days),item.season_year));
  const valid=items.length>0&&next.every(Boolean)&&reason.trim().length>=3;
  useEffect(()=>{const dialog=ref.current;dialog?.showModal();return()=>dialog?.close()},[]);
  async function save(){
    setBusy(true);setError('');
    try{
      const result=await api<{count:number}>('/agronomy/work/reschedule',{method:'POST',body:JSON.stringify({
        items:items.map(item=>({id:item.id,expected_revision:item.revision})),days:Number(days),reason:reason.trim(),
      })});
      onSaved(result.count);
    }catch(e){
      setError(e instanceof ApiError&&[403,404,409,422].includes(e.status)?
        t(e.status===409?'conflict':e.status===403?'forbidden':e.status===404?'unavailable':'invalid'):(e as Error).message);
    }finally{setBusy(false)}
  }
  return <dialog ref={ref} className="dialog work-reschedule" aria-labelledby="reschedule-title"
    onCancel={e=>{e.preventDefault();if(!busy)onClose()}}>
    <div className="dialog-head"><div><span className="eyebrow">{t('selected')}: {items.length}</span><h2 id="reschedule-title"><CalendarClock size={22}/>{t('title')}</h2></div><button type="button" className="icon-btn" disabled={busy} aria-label={t('cancel')} onClick={onClose}><X size={20}/></button></div>
    <form onSubmit={e=>{e.preventDefault();if(valid&&!busy)void save()}}>
      <label>{t('days')}<input autoFocus type="number" min="-365" max="365" step="1" required value={days} disabled={busy} onChange={e=>setDays(e.target.value)} aria-describedby="reschedule-days-hint"/></label>
      <p className="planning-hint" id="reschedule-days-hint">{t('daysHint')}</p>
      <label>{t('reason')}<textarea required minLength={3} maxLength={500} value={reason} disabled={busy} placeholder={t('reasonPlaceholder')} onChange={e=>setReason(e.target.value)}/></label>
      <h3>{t('preview')}</h3>
      <p className="planning-hint">{t('window')}</p>
      <ul className="reschedule-preview">{items.map((item,i)=><li key={item.id}><div><strong>{item.title}</strong><small>{item.field_name} · {item.season_year}</small></div><div className="reschedule-dates"><time>{item.planned_date}</time><ArrowRight size={14}/>{next[i]?<time>{next[i]}</time>:<span className="danger">{t('invalid')}</span>}</div></li>)}</ul>
      <p className="planning-atomic">{t('atomic')}</p>
      {error&&<div className="error-banner" role="alert">{error}</div>}
      <div className="farm-actions"><button type="button" className="btn" disabled={busy} onClick={onClose}>{t('cancel')}</button><button className="btn primary" disabled={!valid||busy}>{t(busy?'saving':'save')}</button></div>
    </form>
  </dialog>;
}
