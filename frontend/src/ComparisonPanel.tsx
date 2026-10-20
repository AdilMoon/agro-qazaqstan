import {useEffect,useMemo,useRef,useState} from 'react';
import type {FormEvent} from 'react';
import {ArrowRight,ArrowUpRight,ArrowDownRight,GitCompareArrows,Download,Info,LoaderCircle,TriangleAlert} from 'lucide-react';
import {api,ApiError,download} from './api';
import type {Analysis,Layer} from './api';
import type {Lang} from './i18n';
import {fmt} from './i18n';
import {analysisT} from './analysisI18n';
import {observations,laterObservations,comparisonQuery} from './comparison';
import type {Comparison} from './comparison';

export default function ComparisonPanel({analyses,layers,lang}:{analyses:Analysis[];layers:Layer[];lang:Lang}){
 const t=analysisT(lang);
 const [index,setIndex]=useState('NDVI'),[first,setFirst]=useState(''),[second,setSecond]=useState('');
 const [result,setResult]=useState<Comparison|null>(null),[busy,setBusy]=useState(false),[exporting,setExporting]=useState(false),[error,setError]=useState(''),[requestId,setRequestId]=useState<string|null>(null);
 const pending=useRef<AbortController|null>(null);
 const choices=useMemo(()=>observations(analyses,layers,index),[analyses,layers,index]);
 const later=laterObservations(choices,first);
 function clear(){pending.current?.abort();setResult(null);setError('');setRequestId(null);setBusy(false)}
 useEffect(()=>()=>pending.current?.abort(),[]);
 useEffect(()=>{if(first&&!choices.some(a=>a.id===first)){pending.current?.abort();setFirst('');setSecond('');setResult(null);setBusy(false)}},[choices,first]);
 async function compare(event:FormEvent){
  event.preventDefault();clear();const controller=new AbortController();pending.current=controller;setBusy(true);
  try{const data=await api<Comparison>('/analysis-comparisons?'+comparisonQuery(first,second),{signal:controller.signal});if(!controller.signal.aborted)setResult(data)}
  catch(e){if((e as Error).name!=='AbortError'){setError((e as Error).message);setRequestId(e instanceof ApiError?e.requestId:null)}}
  finally{if(!controller.signal.aborted)setBusy(false)}
 }
 const number=(v:number|null,places=3)=>v==null?'—':fmt(v,lang,places);
 const signed=(v:number|null,places=3)=>v==null?'—':(v>0?'+':'')+number(v,places);
 const label=(a:typeof choices[number])=>a.date+' · '+(layers.find(l=>l.id===a.layer_id)?.name||a.code)+' · '+a.code;
 const firstJob=choices.find(a=>a.id===first),secondJob=choices.find(a=>a.id===second);
 return <section className="comparison-panel">
  <div className="comparison-intro"><div><span className="eyebrow">TEMPORAL INSIGHTS</span><h2>{t('title')}</h2><p>{t('intro')}</p></div><div className="comparison-symbol" aria-hidden="true"><GitCompareArrows size={38}/></div></div>
  <form className="comparison-controls" onSubmit={compare}>
   <label>{t('index')}<select value={index} onChange={e=>{clear();setIndex(e.target.value);setFirst('');setSecond('')}}>{['NDVI','EVI','SAVI','NDWI'].map(i=><option key={i}>{i}</option>)}</select></label>
   <label>{t('first')}<select value={first} required onChange={e=>{clear();setFirst(e.target.value);setSecond('')}}><option value="">{t('select')}</option>{choices.map(a=><option key={a.id} value={a.id}>{label(a)}</option>)}</select></label>
   <ArrowRight size={18} className="comparison-arrow" aria-hidden="true"/>
   <label>{t('second')}<select value={second} required disabled={!first} onChange={e=>{clear();setSecond(e.target.value)}}><option value="">{t('select')}</option>{later.map(a=><option key={a.id} value={a.id}>{label(a)}</option>)}</select></label>
   <button className="btn primary" disabled={busy||!firstJob||!secondJob}>{busy?<LoaderCircle className="spin" size={16}/>:<GitCompareArrows size={16}/>} {t(busy?'loading':'run')}</button>
  </form>
  <p className="comparison-hint">{t('recent')}</p>
  {error&&<div className="comparison-error" role="alert"><TriangleAlert size={20}/><div><b>{t('error')}</b><p>{error}</p>{requestId&&<small>{t('request')}: {requestId}</small>}</div></div>}
  <div aria-busy={busy} aria-live="polite">
   {busy?<div className="comparison-skeleton" role="status"><span>{t('loading')}</span><i/><i/><i/></div>:result?<div className="comparison-result" key={result.first.id+result.second.id}>
    <div className="comparison-summary"><div><span className="comparison-period">{result.first.acquired_at}<ArrowRight size={14}/>{result.second.acquired_at}</span><p>{result.days_between} {t('days')} · {t(result.scope)}</p></div><button className="btn" disabled={exporting} onClick={async()=>{setExporting(true);try{await download('/analysis-comparisons/export?'+comparisonQuery(result.first.id,result.second.id))}catch(e){if((e as Error).name!=='AbortError')setError((e as Error).message)}finally{setExporting(false)}}}><Download size={15}/>{t('export')}</button></div>
    <div className="comparison-metrics"><article className="comparison-delta"><small>{t('change')} · {result.index}</small><strong>{result.mean_delta<0?<ArrowDownRight size={32}/>:<ArrowUpRight size={32}/>} {signed(result.mean_delta)}</strong><span>{signed(result.relative_delta_percent,1)}{result.relative_delta_percent!==null?'%':''} · {t('relative')}</span></article>
     {[result.first,result.second].map((observation,i)=><article className="comparison-value" key={observation.id}><small>{t(i?'second':'first')}</small><strong>{number(observation.mean)}</strong><span>{observation.acquired_at}</span><code>{observation.code}</code></article>)}
    </div>
    <div className="comparison-quality"><section className="card"><div className="card-heading"><h2>{t('quality')}</h2><Info size={17}/></div><div className="table-scroll"><table><thead><tr><th>{t('metric')}</th><th>{t('first')}</th><th>{t('second')}</th></tr></thead><tbody>{([{key:'valid_pixels',label:'pixels',places:0},{key:'low_threshold',label:'threshold',places:3},{key:'low_percent',label:'low',places:1}] as const).map(row=><tr key={row.key}><td>{t(row.label)}</td><td>{number(result.first[row.key],row.places)}{row.key==='low_percent'&&result.first[row.key]!==null?'%':''}</td><td>{number(result.second[row.key],row.places)}{row.key==='low_percent'&&result.second[row.key]!==null?'%':''}</td></tr>)}</tbody></table></div></section>
     <aside className="comparison-notes"><h3><Info size={17}/>{t('scope')}: {t(result.scope)}</h3><p>{t('method')}</p><p>{t('interpret')}</p>{result.warnings.length>0&&<ul>{result.warnings.map(w=><li key={w}><TriangleAlert size={14}/><span>{t(w)}</span></li>)}</ul>}</aside></div>
   </div>:!error&&<div className="comparison-empty"><GitCompareArrows size={34}/><h3>{t('empty')}</h3><p>{t(choices.length<2?'notEnough':'emptyHint')}</p></div>}
  </div>
 </section>
}
