import {useEffect,useRef,useState} from 'react';
import {Search,Trash2,X} from 'lucide-react';
import {api,ApiError} from './api';
import type {User} from './api';
import type {Lang} from './i18n';
import {translator} from './i18n';
import './adminUsers.css';

const words:Record<string,[string,string,string]>={
 search:['Аты, email немесе код бойынша іздеу','Поиск по имени, почте или коду','Search name, email or code'],
 empty:['Пайдаланушылар табылмады','Пользователи не найдены','No users found'],
 delete:['Аккаунтты жою','Удалить аккаунт','Delete account'],
 warning:['Аты мен email жойылады, барлық сессиялар тоқтатылады. Аккаунтты қалпына келтіру мүмкін емес. Шаруашылық деректері мен тарихы сақталып, әкімшіге қолжетімді болады.','Имя и почта будут удалены, все сессии завершены. Восстановить аккаунт нельзя. Данные хозяйства и история сохранятся и будут доступны администратору.','Name and email will be removed and all sessions revoked. The account cannot be restored. Farm records and history remain available to the administrator.'],
 reason:['Жою себебі','Причина удаления','Reason for deletion'],
 abusive_profile:['Қорлайтын профиль деректері','Оскорбительные данные профиля','Abusive profile data'],
 spam:['Спам','Спам','Spam'], duplicate:['Қайталанатын аккаунт','Дубликат аккаунта','Duplicate account'], other:['Басқа себеп','Другая причина','Other reason'],
 confirm:['Растау үшін пайдаланушы кодын енгізіңіз','Для подтверждения введите код пользователя','Enter the user code to confirm'],
 protected:['Өзіңізді немесе әкімшіні жоюға болмайды. Басқа әкімші үшін алдымен рөлін өзгертіңіз.','Нельзя удалить себя или администратора. Для другого администратора сначала измените роль.','You cannot delete yourself or an administrator. Change another administrator’s role first.'],
 block:['Бұғаттау','Заблокировать','Block'], unblock:['Бұғаттан шығару','Разблокировать','Unblock'],
 blockHint:['Уақытша шектеу үшін бұғаттауды қолданыңыз.','Для временного ограничения используйте блокировку.','Use blocking for a temporary restriction.'],
 saved:['Өзгерістер сақталды','Изменения сохранены','Changes saved'], removed:['Аккаунт жойылды','Аккаунт удалён','Account deleted'],
 failure:['Әрекет орындалмады. Деректерді жаңартып, қайталаңыз.','Не удалось выполнить действие. Обновите данные и повторите попытку.','Action failed. Refresh the data and try again.'],
 conflict:['Аккаунт өзгерді немесе растау коды қате. Тізімді жаңартыңыз.','Аккаунт изменился или код подтверждения неверен. Обновите список.','Account changed or confirmation code is incorrect. Refresh the list.'],
 prev:['Артқа','Назад','Previous'], next:['Келесі','Далее','Next'],
};

export default function AdminUsers({currentUser,lang,onChanged}:{currentUser:User;lang:Lang;onChanged:()=>Promise<void>}){
 const common=translator(lang),t=(key:string)=>words[key]?.[{kk:0,ru:1,en:2}[lang]]||common(key);
 const [query,setQuery]=useState(''),[offset,setOffset]=useState(0),[version,setVersion]=useState(0);
 const [users,setUsers]=useState<User[]>([]),[more,setMore]=useState(false),[loading,setLoading]=useState(true);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[success,setSuccess]=useState('');
 const [target,setTarget]=useState<User|null>(null),[confirmation,setConfirmation]=useState(''),[reason,setReason]=useState('abusive_profile');
 const dialog=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
  const controller=new AbortController();setLoading(true);
  const timer=setTimeout(()=>{
   api<User[]>('/users?'+new URLSearchParams({q:query,offset:String(offset),limit:'51'}),{signal:controller.signal})
    .then(rows=>{if(!controller.signal.aborted){setUsers(rows.slice(0,50));setMore(rows.length>50);if(!rows.length&&offset)setOffset(Math.max(0,offset-50))}})
    .catch(e=>{if(!controller.signal.aborted)setError(e instanceof ApiError&&e.status===409?'conflict':'failure')})
    .finally(()=>{if(!controller.signal.aborted)setLoading(false)});
  },200);
  return()=>{clearTimeout(timer);controller.abort()};
 },[query,offset,version]);
 useEffect(()=>{if(target)dialog.current?.showModal();return()=>dialog.current?.close()},[target]);
 async function mutate(action:()=>Promise<unknown>,deleted=false){
  setBusy(true);setError('');setSuccess('');
  try{await action();if(deleted)setTarget(null);setVersion(v=>v+1);await onChanged();setSuccess(deleted?'removed':'saved')}
  catch(e){setError(e instanceof ApiError&&[400,409].includes(e.status)?'conflict':'failure')}
  finally{setBusy(false)}
 }
 function choose(user:User){setTarget(user);setConfirmation('');setReason('abusive_profile');setError('');setSuccess('')}
 return <div className="admin-users">
  <div className="admin-user-toolbar"><label className="admin-user-search"><Search size={18}/><input type="search" aria-label={t('search')} placeholder={t('search')} maxLength={150} value={query} onChange={e=>{setQuery(e.target.value);setOffset(0)}}/></label><button className="btn" disabled={busy||loading} onClick={()=>{setError('');setVersion(v=>v+1)}}>{common('refresh')}</button></div>
  <p className="admin-user-hint">{t('blockHint')}</p>
  {error&&!target&&<div className="inline-error" role="alert">{t(error)}</div>}{success&&<div className="inline-success" role="status">{t(success)}</div>}
  {loading?<p role="status">{common('loading')}</p>:!users.length?<p>{t('empty')}</p>:<div className="table-scroll"><table><thead><tr>{['name','email','role','status','actions'].map(key=><th key={key}>{common(key)}</th>)}</tr></thead><tbody>{users.map(user=><tr key={user.id}>
   <td><b>{user.name}</b><small>{user.code}</small></td><td>{user.email}</td>
   <td><select aria-label={common('role')+' '+user.code} disabled={busy||user.id===currentUser.id} value={user.role} onChange={e=>{const role=e.target.value;mutate(()=>api('/users/'+user.id,{method:'PATCH',body:JSON.stringify({role,active:user.active})}))}}>{['ADM','ANL','FRM','GST'].map(role=><option key={role} value={role}>{common('role'+role)}</option>)}</select></td>
   <td><span className={'status '+(user.active?'completed':'failed')}>{common(user.active?'active':'inactive')}</span></td>
   <td><div className="admin-user-actions"><button className="btn small" disabled={busy||user.id===currentUser.id} onClick={()=>mutate(()=>api('/users/'+user.id,{method:'PATCH',body:JSON.stringify({role:user.role,active:!user.active})}))}>{t(user.active?'block':'unblock')}</button><button className="btn small danger" aria-label={t('delete')+' '+user.code} title={user.role==='ADM'?t('protected'):t('delete')} disabled={busy||user.id===currentUser.id||user.role==='ADM'} onClick={()=>choose(user)}><Trash2 size={16}/>{common('delete')}</button></div></td>
  </tr>)}</tbody></table></div>}
  <div className="admin-user-pagination"><button className="btn small" disabled={!offset||busy||loading} onClick={()=>setOffset(v=>Math.max(0,v-50))}>{t('prev')}</button><span>{offset/50+1}</span><button className="btn small" disabled={!more||busy||loading} onClick={()=>setOffset(v=>v+50)}>{t('next')}</button></div>
  {target&&<dialog ref={dialog} className="dialog admin-delete-dialog" aria-labelledby="admin-delete-title" onCancel={e=>{e.preventDefault();if(!busy)setTarget(null)}}><div className="dialog-head"><h2 id="admin-delete-title">{t('delete')}</h2><button className="icon-btn" aria-label={common('close')} disabled={busy} onClick={()=>setTarget(null)}><X size={20}/></button></div><form onSubmit={e=>{e.preventDefault();if(confirmation.trim()===target.code)mutate(()=>api('/users/'+target.id,{method:'DELETE',body:JSON.stringify({confirmation_code:confirmation.trim(),reason})}),true)}}>
   <p><b>{target.name}</b><br/>{target.email}</p><div className="admin-delete-warning">{t('warning')}</div>
   <label>{t('reason')}<select value={reason} disabled={busy} onChange={e=>setReason(e.target.value)}>{['abusive_profile','spam','duplicate','other'].map(key=><option key={key} value={key}>{t(key)}</option>)}</select></label>
   <label>{t('confirm')}: <strong>{target.code}</strong><input value={confirmation} required autoComplete="off" spellCheck={false} disabled={busy} onChange={e=>setConfirmation(e.target.value)}/></label>
   {error&&<div className="inline-error" role="alert">{t(error)}</div>}<div className="dialog-actions"><button type="button" className="btn" disabled={busy} onClick={()=>setTarget(null)}>{common('cancel')}</button><button className="btn admin-delete-submit" disabled={busy||confirmation.trim()!==target.code}><Trash2 size={16}/>{busy?common('loading'):t('delete')}</button></div>
  </form></dialog>}
 </div>;
}
