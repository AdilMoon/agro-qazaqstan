import {useEffect,useState} from 'react';
import type {ReactNode} from 'react';
import {Leaf,ArrowRight} from 'lucide-react';
import type {Lang} from './i18n';
import {useReducedMotion} from './useReducedMotion';
import {monitorT} from './monitorI18n';
import './monitor.css';

const key='agro-brand-intro:v1';
function alreadySeen(){try{return sessionStorage.getItem(key)==='seen'}catch{return false}}
export default function BrandReveal({children,lang}:{children:ReactNode;lang:Lang}){
  const reduced=useReducedMotion();
  const [done,setDone]=useState(()=>reduced||alreadySeen()),[leaving,setLeaving]=useState(false);
  function finish(){try{sessionStorage.setItem(key,'seen')}catch{/* The app remains usable when storage is blocked. */}setDone(true)}
  useEffect(()=>{
    if(done)return;
    if(reduced){finish();return}
    const exit=setTimeout(()=>setLeaving(true),1500),complete=setTimeout(finish,1850);
    return()=>{clearTimeout(exit);clearTimeout(complete)};
  },[done,reduced]);
  useEffect(()=>{if(done)return;const previous=document.body.style.overflow;document.body.style.overflow='hidden';return()=>{document.body.style.overflow=previous}},[done]);
  return <><div className={done?'application-revealed':'application-waiting'} inert={!done} aria-hidden={!done}>{children}</div>{!done&&<div className={'brand-reveal '+(leaving?'leaving':'')} role="dialog" aria-modal="true" aria-label="Agro Qazaqstan" onKeyDown={e=>{if(e.key==='Escape')finish()}}>
    <div className="brand-reveal-orbit" aria-hidden="true"/><div className="brand-reveal-content"><div className="brand-reveal-symbol"><Leaf size={62} strokeWidth={1.25}/></div><div className="brand-reveal-name">agro<span>qazaqstan</span></div><p>{monitorT(lang)('welcome')}</p><div className="brand-reveal-line" aria-hidden="true"/></div>
    <button autoFocus className="brand-reveal-skip" onClick={finish}>{monitorT(lang)('skip')}<ArrowRight size={15}/></button><small className="brand-reveal-signature">ҚАЗАҚСТАН · WEB-GIS</small>
  </div>}</>;
}
