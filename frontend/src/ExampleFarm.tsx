import {useState} from 'react';
import {Sprout,ArrowUpRight} from 'lucide-react';
import {post} from './api';
import type {Lang} from './i18n';
import './exampleFarm.css';

const copy={
  kk:{title:'Деректермен жұмыс істеп көріңіз',text:'12 алқап, 2 маусым және 96 жұмыс. Жеке демошаруашылық ашылады; өз деректеріңіз өзгермейді.',button:'Демошаруашылықты ашу',busy:'Дайындалуда…',error:'Демошаруашылық ашылмады. Қайта көріңіз.'},
  ru:{title:'Попробуйте работу с готовыми данными',text:'12 полей, 2 сезона и 96 работ. Откроется отдельное учебное хозяйство; ваши данные останутся без изменений.',button:'Открыть демохозяйство',busy:'Подготавливаем…',error:'Не удалось открыть демохозяйство. Попробуйте ещё раз.'},
  en:{title:'Explore a farm with data',text:'12 fields, 2 seasons and 96 tasks. Open a separate example farm; your existing data stays unchanged.',button:'Open example farm',busy:'Preparing…',error:'Could not open the example farm. Please try again.'},
};
export default function ExampleFarm({lang,onOpen}:{lang:Lang;onOpen:(id:string)=>Promise<void>}){
  const t=copy[lang], [busy,setBusy]=useState(false),[error,setError]=useState(false);
  async function open(){setBusy(true);setError(false);try{const result=await post<{id:string}>('/workspaces/example',{});await onOpen(result.id)}catch{setError(true)}finally{setBusy(false)}}
  return <section className="example-farm"><div className="example-farm-icon"><Sprout size={29}/></div><div className="example-farm-copy"><span className="tag amber">DEMO · 2025–2026</span><h2>{t.title}</h2><p>{t.text}</p>{error&&<p role="alert" className="example-farm-error">{t.error}</p>}</div><button className="btn primary" disabled={busy} onClick={open}>{busy?t.busy:t.button}<ArrowUpRight size={17}/></button></section>;
}
