import type {Analysis,Layer} from './api';
export type Observation={id:string;code:string;acquired_at:string;mean:number;valid_pixels:number|null;low_percent:number|null;low_threshold:number|null;demo:boolean};
export type Comparison={index:string;first:Observation;second:Observation;mean_delta:number;relative_delta_percent:number|null;days_between:number;low_percent_delta:number|null;valid_pixels_delta_percent:number|null;scope:'aoi'|'whole_layer';method:string;warnings:string[];limitations:string[]};
export function observations(jobs:Analysis[],layers:Layer[],index:string){
 return jobs.filter(a=>a.status==='completed'&&a.index===index&&Number.isFinite(a.statistics.mean))
  .map(a=>({...a,date:layers.find(l=>l.id===a.layer_id)?.metadata.acquired_at||a.statistics.acquired_at||''}))
  .filter(a=>/^\d{4}-\d{2}-\d{2}$/.test(a.date))
  .sort((a,b)=>a.date.localeCompare(b.date)||a.code.localeCompare(b.code));
}
export function laterObservations(jobs:ReturnType<typeof observations>,firstId:string){
 const first=jobs.find(a=>a.id===firstId);
 return first?jobs.filter(a=>a.id!==first.id&&a.date>=first.date):[];
}
export function comparisonQuery(first:string,second:string){return new URLSearchParams({first_id:first,second_id:second}).toString()}
