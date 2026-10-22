export type User={id:string;code:string;name:string;email:string;role:'ADM'|'ANL'|'FRM'|'GST';active:boolean;email_verified?:boolean;workspace_id:string;workspace_role:string};
export type Layer={id:string;code:string;name:string;kind:'VEC'|'RST';access:string;owner_id:string;workspace_id:string;revision:number;description:string;region:string;demo:boolean;created_at:string;feature_count:number;area_ha:number;metadata:{scene_id?:string;clear_percent?:number;source?:string;acquired_at?:string;bounds?:number[];crs?:string;bands?:Record<string,number>;scale?:number}};
export type Analysis={id:string;owner_id:string;code:string;layer_id:string;index:string;status:string;progress:number;error?:string;created_at:string;statistics:{mean?:number;min?:number;max?:number;std?:number;valid_pixels?:number;low_percent?:number;histogram?:number[];classes?:Record<string,number>;acquired_at?:string;delta?:number;demo?:boolean}};
export type Anomaly={id:string;code:string;layer_id:string;layer:string;severity:string;message:string;acknowledged:boolean;created_at:string;demo:boolean};
export type Report={id:string;code:string;title:string;format:string;created_at:string};
export type Dashboard={layers:number;features:number;area_ha:number;ndvi:number|null;anomalies:number;demo:boolean;has_demo?:boolean;series:{date:string;index:string;value:number;layer_id:string;demo:boolean;extent:number[]}[];regions:{name:string;area_ha:number;features:number}[]};
export class ApiError extends Error {
  readonly status:number;readonly requestId:string|null;
  constructor(message:string,status:number,requestId:string|null){super(message);this.name='ApiError';this.status=status;this.requestId=requestId}
}
let csrf:string|null=null,workspace:string|null=null,scope=new AbortController();
export function setCsrf(value:string|null){csrf=value}
export function setWorkspace(value:string|null){if(workspace!==value){scope.abort();scope=new AbortController();workspace=value}}
export function workspaceHeaders():Record<string,string>{return workspace?{'X-Workspace-ID':workspace}:{}}
async function request(path:string,options:RequestInit={}){
  const headers=new Headers(options.headers);
  Object.entries(workspaceHeaders()).forEach(([k,v])=>headers.set(k,v));
  if(options.body&&!(options.body instanceof FormData))headers.set('Content-Type','application/json');
  if(csrf)headers.set('X-CSRF-Token',csrf);
  const signal=options.signal?AbortSignal.any([scope.signal,options.signal]):scope.signal;
  const response=await fetch('/api'+path,{...options,headers,signal,credentials:'same-origin'});
  if(!response.ok){const data=await response.json().catch(()=>({detail:'HTTP '+response.status}));throw new ApiError(Array.isArray(data.detail)?data.detail.map((d:{msg:string})=>d.msg).join('; '):data.detail||'Request failed',response.status,response.headers.get('X-Request-ID'))}
  return response;
}
export async function api<T>(path:string,options:RequestInit={}):Promise<T>{return (await request(path,options)).json()}
export async function apiBlob(path:string,signal:AbortSignal):Promise<Blob>{
  const response=await request(path,{signal});
  if(!response.headers.get('Content-Type')?.startsWith('image/'))throw new Error('Expected an image');
  return response.blob();
}
export const post=<T,>(path:string,body:unknown)=>api<T>(path,{method:'POST',body:JSON.stringify(body)});
export async function download(path:string){
  const response=await request(path);const blob=await response.blob();
  const disposition=response.headers.get('Content-Disposition')||'';
  const encoded=disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  let name=disposition.match(/filename="?([^";]+)"?/i)?.[1]||'download';
  if(encoded){try{name=decodeURIComponent(encoded)}catch{/* Keep fallback filename. */}}
  const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
