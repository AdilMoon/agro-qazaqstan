// Rasterio's GDAL wheel needs libexpat, absent from Vercel's minimal runtime.
// Bundle the build image's library and load it before importing Rasterio.
import {existsSync,mkdirSync,copyFileSync} from 'node:fs';
import {join} from 'node:path';
if(process.env.VERCEL==='1'){
  const source=['/usr/lib64/libexpat.so.1','/usr/lib/x86_64-linux-gnu/libexpat.so.1','/lib/x86_64-linux-gnu/libexpat.so.1'].find(existsSync);
  if(!source)throw new Error('The build image is missing libexpat required by GDAL');
  const target=join('backend','native');
  mkdirSync(target,{recursive:true});
  copyFileSync(source,join(target,'libexpat.so.1'));
  console.log('Prepared native XML library for the geospatial runtime');
}
