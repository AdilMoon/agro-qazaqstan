import {useRef,useState} from 'react';
import {RotateCcw,Square,TriangleAlert} from 'lucide-react';
import {api,post} from './api';
import type {Analysis,User} from './api';
import type {Lang} from './i18n';
import {analysisT} from './analysisI18n';
export default function JobActions({job,user,lang,onChanged}:{job:Analysis;user:User|null;lang:Lang;onChanged:(job:Analysis)=>Promise<void>}){
 const t=analysisT(lang),[confirm,setConfirm]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const retryKey=useRef<string|null>(null),inFlight=useRef(false);
 const allowed=!!user&&(user.role==='ADM'||user.role==='ANL'&&job.owner_id===user.id);
 const active=['queued','running'].includes(job.status),terminal=['failed','cancelled'].includes(job.status);
 async function act(action:'cancel'|'retry'){
  if(inFlight.current)return;inFlight.current=true;setBusy(true);setError('');
  try{
   const updated=action==='cancel'?await post<Analysis>('/analyses/'+job.id+'/cancel',{}):await api<Analysis>('/analyses/'+job.id+'/retry',{method:'POST',headers:{'Idempotency-Key':retryKey.current??(retryKey.current=crypto.randomUUID())}});
   setConfirm(false);await onChanged(updated);
  }catch(e){if((e as Error).name!=='AbortError')setError((e as Error).message)}
  finally{inFlight.current=false;setBusy(false)}
 }
 if(!active&&!terminal)return null;
 return <div className="job-actions">
  {job.status==='cancelled'&&<p>{t('cancelledHint')}</p>}
  {job.status==='failed'&&<p>{t('failedHint')}</p>}
  {error&&<p className="inline-error" role="alert"><TriangleAlert size={15}/> {error}</p>}
  {allowed&&active&&(confirm?<div className="job-confirm"><b>{t('cancelQuestion')}</b><button className="btn small" disabled={busy} onClick={()=>setConfirm(false)}>{t('keep')}</button><button className="btn small danger-solid" disabled={busy} onClick={()=>act('cancel')}>{t('confirm')}</button></div>:<button className="btn small" onClick={()=>setConfirm(true)}><Square size={13}/>{t('cancelJob')}</button>)}
  {allowed&&terminal&&(user?.role==='ADM'||['owner','manager','editor'].includes(user?.workspace_role||''))&&<button className="btn small" disabled={busy} onClick={()=>act('retry')}><RotateCcw size={15}/>{t('retry')}</button>}
 </div>
}
