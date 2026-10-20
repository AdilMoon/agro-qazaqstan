/** Calendar-day arithmetic in UTC; no daylight-saving or local timezone shift. */
export function rescheduledDate(iso:string, days:number, seasonYear:number):string|null {
  if(!/^\d{4}-\d{2}-\d{2}$/.test(iso)||!Number.isInteger(days)||days===0||Math.abs(days)>365)return null;
  const date=new Date(iso+'T00:00:00Z');
  if(!Number.isFinite(date.valueOf())||date.toISOString().slice(0,10)!==iso)return null;
  date.setUTCDate(date.getUTCDate()+days);
  if(date.getUTCFullYear()<seasonYear-1||date.getUTCFullYear()>seasonYear+1)return null;
  return date.toISOString().slice(0,10);
}
