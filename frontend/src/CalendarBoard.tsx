import {useEffect,useMemo,useState} from 'react';
import {ArrowUpRight,CalendarDays,Download,RefreshCw,Search,TriangleAlert} from 'lucide-react';
import {api,download} from './api';
import type {User} from './api';
import type {Lang} from './i18n';
import type {Member,Work} from './farmTypes';
import {farmT} from './farmI18n';
import WorkReschedule from './WorkReschedule';
import {planningT} from './planningI18n';

export type CalendarItem=Work&{field_id:string;field_name:string;layer_name:string;season_year:number;crop:string;assignee_name:string|null;is_overdue:boolean;can_edit:boolean};
type CalendarPage={items:CalendarItem[];total:number;offset:number;limit:number;as_of:string;counts:Record<string,number>;cost_kzt:string;days:Record<string,number>};
type Props={year:number;user:User;lang:Lang;members:Member[];onOpen:(fieldId:string,seasonYear:number)=>Promise<void>;onChanged:()=>void};

export default function CalendarBoard({year,user,lang,members,onOpen,onChanged}:Props){
  const t=farmT(lang),locale=lang==='kk'?'kk-KZ':lang==='ru'?'ru-RU':'en-GB';
  const pt=planningT(lang);
  const [selected,setSelected]=useState<Set<string>>(new Set()),[planning,setPlanning]=useState(false),[rescheduled,setRescheduled]=useState(0);
  const [q,setQ]=useState(''),[month,setMonth]=useState(''),[day,setDay]=useState(''),[status,setStatus]=useState(''),[kind,setKind]=useState(''),[assignee,setAssignee]=useState(''),[overdue,setOverdue]=useState(false);
  const [offset,setOffset]=useState(0),[data,setData]=useState<CalendarPage|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[tick,setTick]=useState(0),[busy,setBusy]=useState(false);
  const params=useMemo(()=>{
    const p=new URLSearchParams({year:String(year)});
    for(const [key,value] of Object.entries({q,month,day,status,kind,assignee_id:assignee}))if(value)p.set(key,value);
    if(overdue)p.set('overdue','true');
    return p.toString();
  },[year,q,month,day,status,kind,assignee,overdue]);
  useEffect(()=>{let live=true;const controller=new AbortController();setLoading(true);setData(null);setError('');setSelected(new Set());
    const timer=setTimeout(()=>{api<CalendarPage>('/agronomy/calendar?'+params+'&limit=50&offset='+offset,{signal:controller.signal})
      .then(result=>{
        if(!live)return;
        // Rescheduling can move the last page outside the selected month/day.
        if(offset>0&&offset>=result.total){setOffset(Math.max(0,Math.floor((result.total-1)/50)*50));return}
        setData(result);
      }).catch(e=>{if(live&&e.name!=='AbortError')setError(e.message)}).finally(()=>{if(live)setLoading(false)})},180);
    return()=>{live=false;controller.abort();clearTimeout(timer)}
  },[params,offset,tick]);
  function filter(action:()=>void){action();setOffset(0);setRescheduled(0)}
  async function act(action:()=>Promise<void>){setBusy(true);setError('');try{await action()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  function clear(){setQ('');setMonth('');setDay('');setStatus('');setKind('');setAssignee('');setOverdue(false);setOffset(0)}
  const money=(value:unknown)=>Number(value||0).toLocaleString(locale,{maximumFractionDigits:2});
  const monthNames=Array.from({length:12},(_,m)=>new Date(2024,m,1).toLocaleDateString(locale,{month:'long'}));
  const m=Number(month)-1,first=month?(new Date(year,m,1).getDay()+6)%7:0,length=month?new Date(year,m+1,0).getDate():0;
  const weekdays=Array.from({length:7},(_,d)=>new Date(2024,0,1+d).toLocaleDateString(locale,{weekday:'short'}));
  const selectable=data?.items.filter(item=>item.can_edit&&item.status==='planned')??[];
  const selectedItems=selectable.filter(item=>selected.has(item.id));
  return <section className="calendar-board">
    <div className="farm-section-head"><div><span className="eyebrow">{t('operations')}</span><h2>{t('work')}</h2></div><div className="farm-actions"><button className="btn" disabled={loading||busy||!data?.total} onClick={()=>act(()=>download('/agronomy/calendar/export?'+params))}><Download size={16}/>{t('exportCsv')}</button><button className="icon-btn" aria-label={t('stale')} disabled={loading} onClick={()=>setTick(n=>n+1)}><RefreshCw size={18}/></button></div></div>
    <div className="calendar-filters">
      <label className="calendar-search"><Search size={16}/><input aria-label={t('searchWork')} placeholder={t('searchWork')} value={q} onChange={e=>filter(()=>setQ(e.target.value))}/></label>
      <label>{t('month')}<select value={month} onChange={e=>filter(()=>{setMonth(e.target.value);setDay('')})}><option value="">{t('allYear')}</option>{monthNames.map((name,i)=><option key={name} value={i+1}>{name}</option>)}</select></label>
      <label>{t('workStatus')}<select value={status} onChange={e=>filter(()=>setStatus(e.target.value))}><option value="">{t('all')}</option>{['planned','in_progress','completed','cancelled'].map(s=><option key={s} value={s}>{t(s)}</option>)}</select></label>
      <label>{t('kind')}<select value={kind} onChange={e=>filter(()=>setKind(e.target.value))}><option value="">{t('all')}</option>{['sowing','fertilizing','irrigation','spraying','scouting','harvesting','other'].map(s=><option key={s} value={s}>{t(s==='sowing'?'sowingKind':s)}</option>)}</select></label>
      <label>{t('assignee')}<select value={assignee} onChange={e=>filter(()=>setAssignee(e.target.value))}><option value="">{t('all')}</option><option value={user.id}>{t('mine')}</option>{members.filter(person=>person.user_id!==user.id).map(person=><option key={person.user_id} value={person.user_id}>{person.name}</option>)}</select></label>
    </div>
    <div className="calendar-filter-line"><label className="calendar-check"><input type="checkbox" checked={overdue} onChange={e=>filter(()=>setOverdue(e.target.checked))}/><TriangleAlert size={15}/>{t('onlyOverdue')}</label><button className="text-btn" onClick={clear}>{t('clearFilters')}</button></div>
    {error&&<div className="error-banner" role="alert">{error}<button className="text-btn" onClick={()=>setTick(n=>n+1)}>{t('retry')}</button></div>}
    <div className="calendar-stats" aria-busy={loading}>{[[t('matchingWorks'),data?.total],[t('overdue'),data?.counts.overdue],[t('completed'),data?.counts.completed],[t('recordedCost'),data?money(data.cost_kzt)+' ₸':undefined]].map(([label,value],i)=><div className={i===1?'warning':''} key={String(label)}><small>{label}</small><strong>{loading||!data?'—':value}</strong></div>)}</div>
    {rescheduled>0&&<p className="planning-success" role="status">{pt('success')}: {rescheduled}</p>}
    <div className="planning-toolbar">
      <label><input type="checkbox" checked={selectable.length>0&&selectedItems.length===selectable.length} disabled={loading||!selectable.length} onChange={e=>setSelected(new Set(e.target.checked?selectable.map(item=>item.id):[]))}/>{pt('selectAll')}</label>
      <div className="farm-actions"><span className="planning-count" aria-live="polite">{pt('selected')}: {selectedItems.length}</span>{selectedItems.length>0&&<button className="text-btn" onClick={()=>setSelected(new Set())}>{pt('clear')}</button>}<button className="btn primary" disabled={loading||!selectedItems.length} onClick={()=>setPlanning(true)}><CalendarDays size={16}/>{pt('title')}</button></div>
      <p className="planning-hint">{pt(!loading&&!selectable.length?'none':'hint')}</p>
    </div>
    <div className={'calendar-layout '+(month?'with-month':'')}>
      {month&&<aside className="card month-panel"><div className="farm-section-head"><h3>{monthNames[m]} {year}</h3>{day&&<button className="text-btn" onClick={()=>filter(()=>setDay(''))}>{t('all')}</button>}</div><div className="month-grid">{weekdays.map(w=><span className="weekday" key={w}>{w}</span>)}{Array.from({length:first},(_,i)=><span key={'space'+i}/>)}{Array.from({length},(_,i)=>{
        const d=String(i+1),iso=year+'-'+month.padStart(2,'0')+'-'+d.padStart(2,'0'),count=data?.days[iso]||0;
        return <button key={d} className={(d===day?'chosen ':'')+(iso===data?.as_of?'today':'')} aria-pressed={d===day} aria-label={iso+' · '+count+' '+t('matchingWorks')} onClick={()=>filter(()=>setDay(d===day?'':d))}><b>{d}</b>{count>0&&<span>{count}</span>}</button>
      })}</div><p className="farm-footnote">{t('calendarHint')}</p></aside>}
      <section className="card calendar-agenda" aria-busy={loading}>
        <div className="farm-section-head"><h3>{day?year+'-'+month.padStart(2,'0')+'-'+day.padStart(2,'0'):t('agenda')}</h3><span className="muted">{data?.as_of? t('asOf')+' '+data.as_of:''}</span></div>
        {loading?<div className="farm-empty" role="status"><RefreshCw className="spin" size={24}/>{t('loading')}</div>:!data?.items.length?<div className="farm-empty"><CalendarDays size={32}/><h3>{t('noMatchingWorks')}</h3><p>{t('calendarEmptyHint')}</p></div>:data.items.map(w=><article className={'calendar-task '+(w.is_overdue?'late ':'')+(selected.has(w.id)?'selected-work':'')} key={w.id}><div className="calendar-task-date"><strong>{w.planned_date.slice(8)}</strong><small>{new Date(w.planned_date+'T12:00:00').toLocaleDateString(locale,{month:'short'})}</small></div><div className="calendar-task-body"><div className="calendar-task-meta"><span>{t(w.kind==='sowing'?'sowingKind':w.kind)}</span><span>{w.code}</span></div><h4>{w.title}</h4><button className="text-btn field-link" disabled={busy} onClick={()=>act(()=>onOpen(w.field_id,w.season_year))}>{w.field_name}<ArrowUpRight size={13}/></button><div className="calendar-task-info"><span>{w.assignee_name||t('unassigned')}</span><span>{money(w.cost_kzt)} ₸</span>{w.completed_on&&<span>{t('completedOn')}: {w.completed_on}</span>}</div>{w.notes&&<p>{w.notes}</p>}</div><div className="calendar-task-tags">{w.can_edit&&w.status==='planned'&&<label className="planning-pick"><input type="checkbox" aria-label={pt('select')+': '+w.title} checked={selected.has(w.id)} onChange={e=>setSelected(current=>{const next=new Set(current);if(e.target.checked)next.add(w.id);else next.delete(w.id);return next})}/>{pt('select')}</label>}<span className={'farm-status '+w.status}><i/>{t(w.status)}</span>{w.is_overdue&&<span className="overdue-badge">{t('overdue')}</span>}</div></article>)}
        {data&&data.total>50&&<div className="farm-pagination"><button className="btn" disabled={!offset||loading} onClick={()=>setOffset(n=>n-50)}>{t('prev')}</button><span>{offset+1}–{Math.min(offset+50,data.total)} / {data.total}</span><button className="btn" disabled={offset+50>=data.total||loading} onClick={()=>setOffset(n=>n+50)}>{t('next')}</button></div>}
        <p className="farm-footnote">{t('calendarCostHint')}</p>
      </section>
    </div>
    {planning&&<WorkReschedule items={selectedItems} lang={lang} onClose={()=>setPlanning(false)} onSaved={count=>{setPlanning(false);setSelected(new Set());setRescheduled(count);setTick(n=>n+1);onChanged()}}/>}
  </section>
}
