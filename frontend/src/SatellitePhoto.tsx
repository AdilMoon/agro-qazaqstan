import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {Image as ImageIcon,LoaderCircle,RefreshCw,X,ZoomIn,ZoomOut} from 'lucide-react';
import {apiBlob} from './api';

type Props={path:string;title:string;date?:string;sceneId:string;crop?:boolean;shared?:boolean;t:(key:string)=>string};

/** Reuse the same authenticated blob for the card and dialog; cancel on workspace changes. */
export default function SatellitePhoto({path,title,date,sceneId,crop=false,shared=false,t}:Props){
  const [open,setOpen]=useState(false),[zoom,setZoom]=useState(false);
  const [url,setUrl]=useState(''),[failed,setFailed]=useState(false),[attempt,setAttempt]=useState(0);
  const dialog=useRef<HTMLDialogElement>(null),trigger=useRef<HTMLButtonElement>(null);
  const enabled=crop||open;
  useEffect(()=>{
    if(!enabled)return;
    const controller=new AbortController();let objectUrl='';
    setUrl('');setFailed(false);
    apiBlob(path,controller.signal).then(blob=>{
      if(controller.signal.aborted)return;
      objectUrl=URL.createObjectURL(blob);setUrl(objectUrl);
    }).catch(e=>{if(e.name!=='AbortError')setFailed(true)});
    return()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl)};
  },[path,enabled,attempt]);
  useEffect(()=>{
    if(!open)return;
    const element=dialog.current;
    element?.showModal();setZoom(false);
    const overflow=document.body.style.overflow;document.body.style.overflow='hidden';
    return()=>{element?.close();document.body.style.overflow=overflow;trigger.current?.focus()};
  },[open]);
  const close=()=>setOpen(false);
  const retry=()=>{setFailed(false);setUrl('');setAttempt(n=>n+1)};
  return <>
    <button ref={trigger} type="button" className={crop?'satellite-preview satellite-photo-trigger':'btn small satellite-photo-button'} onClick={()=>setOpen(true)} aria-label={`${t('viewPhoto')}: ${title}`} aria-haspopup="dialog">
      {crop?<>{url&&!failed?<img src={url} alt={title} onError={()=>setFailed(true)}/>:failed?<span><ImageIcon size={24}/>{t('previewError')}</span>:<LoaderCircle size={28} className="satellite-image-spinner"/>}<span className="satellite-photo-caption"><ZoomIn size={16}/>{t('viewPhoto')}</span></>:<><ImageIcon size={16}/>{t('viewPhoto')}</>}
    </button>
    {open&&createPortal(<dialog ref={dialog} className="satellite-viewer" aria-labelledby="satellite-viewer-title" aria-describedby="satellite-viewer-note" onCancel={e=>{e.preventDefault();close()}} onClose={close} onClick={e=>{if(e.target===e.currentTarget)close()}}>
      <div className="satellite-viewer-shell">
        <header><div><span>Sentinel-2 · {date||sceneId.slice(11,19)}</span><h2 id="satellite-viewer-title">{title}</h2></div><button type="button" className="satellite-viewer-close" onClick={close} aria-label={t('close')} autoFocus><X size={22}/></button></header>
        <div className={'satellite-viewer-image'+(zoom?' is-zoomed':'')}>
          {failed?<div className="satellite-viewer-status" role="alert"><ImageIcon size={36}/><p>{t('previewError')}</p><button type="button" className="btn" onClick={retry}><RefreshCw size={16}/>{t('retry')}</button></div>:url?<img src={url} alt={`${title} · ${t(crop?'cropPhoto':'scenePhoto')}`} onError={()=>setFailed(true)}/>:<div className="satellite-viewer-status" role="status"><LoaderCircle size={36} className="satellite-image-spinner"/><p>{t('loadingPhoto')}</p></div>}
        </div>
        <footer><div className="satellite-viewer-tools"><span className="tag green">{t(crop?'cropPhoto':'scenePhoto')}</span>{shared&&<span className="tag">{t('sharedPhoto')}</span>}<button type="button" className="btn small" disabled={!url||failed} onClick={()=>setZoom(v=>!v)} aria-pressed={zoom}>{zoom?<ZoomOut size={16}/>:<ZoomIn size={16}/>} {t(zoom?'fitPhoto':'zoomPhoto')}</button></div><p id="satellite-viewer-note">{t(crop?'cropNote':'sceneNote')}</p><small>{sceneId} · {crop?'Contains modified Copernicus Sentinel data':'Copernicus Sentinel data'} · Earth Search / Element 84</small></footer>
      </div>
    </dialog>,document.body)}
  </>;
}
