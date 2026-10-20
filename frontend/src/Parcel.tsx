export function Parcel({geometry}:{geometry:GeoJSON.Geometry}){
  const polygons=geometry.type==='Polygon'?[geometry.coordinates]:geometry.type==='MultiPolygon'?geometry.coordinates:[];
  const points=polygons.flat(2);
  if(!points.length)return null;
  const bounds=points.reduce((b,p)=>[Math.min(b[0],p[0]),Math.min(b[1],p[1]),Math.max(b[2],p[0]),Math.max(b[3],p[1])],[Infinity,Infinity,-Infinity,-Infinity]);
  const [minX,minY,maxX,maxY]=bounds;const cos=Math.cos((minY+maxY)/2*Math.PI/180),w=(maxX-minX)*cos,h=maxY-minY;
  const scale=110/Math.max(w,h,1e-9),dx=(180-w*scale)/2,dy=(150-h*scale)/2;
  const path=polygons.map(p=>p.map(r=>r.map((pt,i)=>(i?'L':'M')+(dx+(pt[0]-minX)*cos*scale).toFixed(2)+','+(150-dy-(pt[1]-minY)*scale).toFixed(2)).join(' ')+' Z').join(' ')).join(' ');
  return <svg className="parcel-svg" viewBox="0 0 180 150" aria-hidden="true"><path d="M0 30H180M0 60H180M0 90H180M0 120H180M30 0V150M60 0V150M90 0V150M120 0V150M150 0V150" stroke="currentColor" opacity=".08"/><path d={path} fill="currentColor" fillOpacity=".16" stroke="currentColor" strokeWidth="1.8" fillRule="evenodd"/><text x="162" y="20" fontSize="9" fill="currentColor">N</text><path d="M165 23v12m-3-9 3-3 3 3" stroke="currentColor" fill="none"/></svg>
}
