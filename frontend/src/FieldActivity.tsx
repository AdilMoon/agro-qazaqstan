import {useEffect, useState} from 'react';
import {ArrowDown, ArrowRight, Check, Clock3, History, RefreshCw, Sprout, Tractor} from 'lucide-react';
import {api} from './api';
import type {Lang} from './i18n';
import {farmT} from './farmI18n';
import './fieldActivity.css';

type Event = {
  id:number; action:string; entity_type:'season'|'work'; entity_id:string;
  object_code:string; season_year:number; actor_name:string|null; created_at:string;
  previous_status:string|null; status:string|null; changed_fields:string[];
};
type Page = {items:Event[]; total:number; next_before_id:number|null; limit:number};
const copy:Record<string,[string,string,string]> = {
  title:['Өзгерістер журналы','История изменений','Activity log'],
  subtitle:['Маусымдар мен жұмыстар: кім және қашан өзгертті','Сезоны и работы: кто и когда внёс изменения','Seasons and field work: who changed what and when'],
  all:['Барлық оқиғалар','Все события','All events'],
  season:['Маусымдар','Сезоны','Seasons'],
  work:['Жұмыстар','Работы','Field work'],
  year:['Таңдалған маусым','Выбранный сезон','Selected season'],
  allYears:['Барлық маусымдар','Все сезоны','All seasons'],
  refresh:['Жаңарту','Обновить','Refresh'],
  empty:['Оқиғалар әлі жоқ','Событий пока нет','No activity yet'],
  emptyNote:['Маусым немесе жұмыс өзгергенде, жазба осы жерде пайда болады.','Здесь появятся записи о создании и изменении сезонов и работ.','Creating or updating a season or field task will appear here.'],
  more:['Бұрынғы оқиғалар','Более ранние события','Earlier activity'],
  actor:['Пайдаланушы қолжетімсіз','Пользователь недоступен','User unavailable'],
  changed:['Өзгерген өрістер','Изменённые поля','Changed fields'],
  shown:['Көрсетілген оқиғалар','Показано событий','Events shown'],
  local:['Уақыт құрылғыңыздың уақыт белдеуінде көрсетілген','Время указано в часовом поясе вашего устройства','Times are shown in your device’s time zone'],
  failed:['Журналды жүктеу мүмкін болмады','Не удалось загрузить журнал','Unable to load activity'],
  'season.created':['Маусым құрылды','Создан сезон','Season created'],
  'season.updated':['Маусым жаңартылды','Изменён сезон','Season updated'],
  'season.status_changed':['Маусым мәртебесі өзгерді','Изменён статус сезона','Season status changed'],
  'work.created':['Жұмыс жоспарланды','Запланирована работа','Work scheduled'],
  'work.updated':['Жұмыс жаңартылды','Изменена работа','Work updated'],
  'work.status_changed':['Жұмыс мәртебесі өзгерді','Изменён статус работы','Work status changed'],
};
const fieldLabels:Record<string,string> = {
  area_ha:'area',sowing_date:'sowing',harvest_date:'harvest',harvest_t:'harvestTotal',
  planned_date:'plannedDate',cost_kzt:'cost',assignee_id:'assignee',
};

export default function FieldActivity({fieldId,year,lang}:{fieldId:string;year:number;lang:Lang}){
  const t=(key:string)=>copy[key]?.[{kk:0,ru:1,en:2}[lang]]||key;
  const ft=farmT(lang),locale=lang==='kk'?'kk-KZ':lang==='ru'?'ru-RU':'en-GB';
  function formatTime(value:string){
    const date=new Date(value);
    // Some embedded browsers lack Kazakh month names; numeric dates remain readable.
    if(lang==='kk'){
      const pad=(n:number)=>String(n).padStart(2,'0');
      return `${pad(date.getDate())}.${pad(date.getMonth()+1)}.${date.getFullYear()}, ${pad(date.getHours())}:${pad(date.getMinutes())}`;
    }
    return date.toLocaleString(locale,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'});
  }
  const [kind,setKind]=useState(''),[allYears,setAllYears]=useState(false);
  const [items,setItems]=useState<Event[]>([]),[total,setTotal]=useState(0);
  const [cursor,setCursor]=useState<number|null>(null),[next,setNext]=useState<number|null>(null);
  const [loading,setLoading]=useState(true),[error,setError]=useState(false),[revision,setRevision]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);setError(false);
    if(cursor===null){setItems([]);setTotal(0);setNext(null)}
    const params=new URLSearchParams({limit:'20'});
    if(kind)params.set('kind',kind);
    if(!allYears)params.set('year',String(year));
    if(cursor!==null)params.set('before_id',String(cursor));
    api<Page>('/fields/'+encodeURIComponent(fieldId)+'/activity?'+params,{signal:controller.signal})
      .then(page=>{if(!controller.signal.aborted){
        setItems(previous=>cursor===null?page.items:[...previous,...page.items.filter(e=>!previous.some(p=>p.id===e.id))]);
        setTotal(page.total);setNext(page.next_before_id);
      }})
      .catch(()=>{if(!controller.signal.aborted)setError(true)})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false)});
    return()=>controller.abort();
  },[fieldId,year,kind,allYears,cursor,revision]);
  function reset(){setCursor(null);setItems([]);setNext(null);setRevision(n=>n+1)}
  return <section className="card farm-panel field-activity" aria-label={t('title')}>
    <div className="activity-heading"><div className="activity-heading-icon"><History size={23}/></div><div><h3>{t('title')}</h3><p>{t('subtitle')}</p></div>
      <button type="button" className="btn small" disabled={loading} onClick={reset} aria-label={t('refresh')}><RefreshCw size={15}/>{t('refresh')}</button>
    </div>
    <div className="activity-controls">
      <div className="activity-filters" role="group" aria-label={t('all')}>
        {['','season','work'].map(value=><button type="button" key={value} aria-pressed={kind===value} onClick={()=>{setKind(value);reset()}}>{t(value||'all')}</button>)}
      </div>
      <label><Clock3 size={15}/><select aria-label={t('year')} value={allYears?'all':'year'} onChange={e=>{setAllYears(e.target.value==='all');reset()}}><option value="year">{year} · {t('year')}</option><option value="all">{t('allYears')}</option></select></label>
    </div>
    {error&&<div className="activity-error" role="alert"><span>{t('failed')}</span><button className="text-btn" onClick={()=>setRevision(n=>n+1)}>{ft('retry')}</button></div>}
    {loading&&!items.length?<div className="activity-loading" role="status" aria-live="polite"><span>{ft('loading')}</span><i/><i/><i/></div>:
      !items.length&&!error?<div className="farm-empty compact"><History size={30}/><h4>{t('empty')}</h4><p>{t('emptyNote')}</p></div>:
      <ol className="activity-list">{items.map(event=><li key={event.id}>
        <span className={'activity-dot '+event.entity_type}>{event.status==='completed'||event.status==='closed'?<Check size={17}/>:event.entity_type==='season'?<Sprout size={17}/>:<Tractor size={17}/>}</span>
        <div className="activity-body"><div className="activity-event-head"><strong>{t(event.action)}</strong><time dateTime={event.created_at}>{formatTime(event.created_at)}</time></div>
          <p className="activity-meta">{event.actor_name||t('actor')} <span>·</span> {event.season_year} <span>·</span> <code>{event.object_code}</code></p>
          {event.status&&<div className="activity-transition">{event.previous_status&&<><span className={'farm-status '+event.previous_status}>{ft(event.previous_status)}</span><ArrowRight size={14}/></>}<span className={'farm-status '+event.status}>{ft(event.status)}</span></div>}
          {event.changed_fields.length>0&&<p className="activity-changes">{t('changed')}: {event.changed_fields.map(key=>ft(fieldLabels[key]||key)).join(', ')}</p>}
        </div>
      </li>)}</ol>}
    {!!items.length&&<footer className="activity-footer"><div><span>{t('shown')}: {items.length} / {total}</span><small>{t('local')}</small></div>{next!==null&&<button className="btn" disabled={loading||error} onClick={()=>setCursor(next)}><ArrowDown size={15}/>{loading?ft('loading'):t('more')}</button>}</footer>}
  </section>
}
