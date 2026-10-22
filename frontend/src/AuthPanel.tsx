import {useState} from 'react';
import type {FormEvent} from 'react';
import {Eye,EyeOff,Leaf,UserPlus} from 'lucide-react';
import {ApiError,post} from './api';
import type {User} from './api';
import type {Lang} from './i18n';
import {authT,authErrorKey,isLocalDemoEmail} from './authI18n';
import './authPanel.css';

export type AuthSession={user:User;csrf:string};
type RegistrationResult=({status:'signed_in'}&AuthSession)|{status:'verification_required';message:string};
type Props={lang:Lang;demo:boolean;registration:boolean;mode:string;onSession:(session:AuthSession)=>Promise<void>};

export default function AuthPanel({lang,demo,registration,mode,onSession}:Props){
  const t=authT(lang);
  const [tab,setTab]=useState<'login'|'register'>('login');
  const [busy,setBusy]=useState(false),[showPassword,setShowPassword]=useState(false);
  const [error,setError]=useState(''),[message,setMessage]=useState('');
  function changeTab(value:'login'|'register'){setTab(value);setError('');setMessage('');setShowPassword(false)}
  async function run(action:()=>Promise<void>){
    setBusy(true);setError('');setMessage('');
    try{await action()}catch(err){setError(err instanceof ApiError?authErrorKey(err.status,tab):'network')}finally{setBusy(false)}
  }
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const form=event.currentTarget,values=new FormData(form);
    const email=String(values.get('email')).trim(),password=String(values.get('password'));
    if(!demo&&isLocalDemoEmail(email)){setError('localOnly');return}
    if(tab==='register'&&password!==String(values.get('confirm'))){setError('mismatch');return}
    await run(async()=>{
      if(tab==='login'){await onSession(await post<AuthSession>('/auth/login',{email,password}));return}
      const result=await post<RegistrationResult>('/auth/register',{name:String(values.get('name')).trim(),email,password});
      if(result.status==='signed_in')await onSession(result);
      else{form.reset();setTab('login');setMessage('sent');setShowPassword(false)}
    });
  }
  return <div className="auth-panel">
    <p className="auth-intro">{t('intro')}</p>
    <div className="tabs auth-tabs" role="group" aria-label={t('signIn')+' / '+t('register')}>
      <button type="button" disabled={busy} aria-pressed={tab==='login'} className={tab==='login'?'active':''} onClick={()=>changeTab('login')}>{t('signIn')}</button>
      {registration&&<button type="button" disabled={busy} aria-pressed={tab==='register'} className={tab==='register'?'active':''} onClick={()=>changeTab('register')}>{t('register')}</button>}
    </div>
    <form onSubmit={submit} aria-busy={busy} key={tab}>
      {tab==='register'&&<label>{t('name')}<input name="name" required minLength={2} maxLength={120} autoComplete="name" disabled={busy}/></label>}
      <label>{t('email')}<input name="email" type="email" required maxLength={254} autoComplete="email" placeholder="you@example.com" disabled={busy}/></label>
      <label>{t('password')}<span className="auth-password"><input name="password" type={showPassword?'text':'password'} required minLength={tab==='register'?12:1} maxLength={72} autoComplete={tab==='login'?'current-password':'new-password'} aria-describedby={tab==='register'?'auth-password-help':undefined} disabled={busy}/><button type="button" className="icon-btn" aria-label={t(showPassword?'hide':'show')} aria-pressed={showPassword} onClick={()=>setShowPassword(!showPassword)}>{showPassword?<EyeOff size={18}/>:<Eye size={18}/>}</button></span></label>
      {tab==='register'&&<><p id="auth-password-help" className="muted">{t('passwordHelp')}</p><label>{t('confirm')}<input name="confirm" type={showPassword?'text':'password'} required minLength={12} maxLength={72} autoComplete="new-password" disabled={busy}/></label><p className="auth-note">{t(mode==='open'?'openHint':'emailHint')}</p></>}
      {error&&<div className="inline-error" role="alert">{t(error)}</div>}
      {message&&<div className="inline-success" role="status">{t(message)}</div>}
      <button className="btn primary full-width" disabled={busy}>{tab==='register'&&<UserPlus size={17}/>} {t(busy?'loading':tab==='register'?'create':'signIn')}</button>
    </form>
    {!registration&&<p className="auth-note">{t('unavailable')}</p>}
    {!demo&&tab==='login'&&<p className="auth-footnote">{t('localOnly')}</p>}
    {demo&&<div className="demo-login"><button className="btn full-width" disabled={busy} onClick={()=>run(async()=>onSession(await post<AuthSession>('/auth/login',{email:'analyst@agro.example',password:'AgroDemo2026!'})))}><Leaf size={16}/>{t('demoAnalyst')}</button><button className="text-btn" disabled={busy} onClick={()=>run(async()=>onSession(await post<AuthSession>('/auth/login',{email:'admin@agro.example',password:'AgroDemo2026!'})))}>{t('demoAdmin')}</button></div>}
  </div>;
}
