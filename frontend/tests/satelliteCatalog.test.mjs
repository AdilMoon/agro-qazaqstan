import {test} from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const {visibleSatelliteLayers}=await import(pathToFileURL(join(process.env.AGRO_TEST_BUILD_DIR,'satelliteCatalog.mjs')));
const api=await import(pathToFileURL(join(process.env.AGRO_TEST_BUILD_DIR,'api.mjs')));

test('workspace catalog includes shared satellite imagery but excludes unrelated private layers',()=>{
  const layers=[
    {id:'own',workspace_id:'farm',access:'INT',metadata:{scene_id:'one'}},
    {id:'showcase',workspace_id:'demo',access:'PUB',metadata:{scene_id:'two'}},
    {id:'other-private',workspace_id:'other',access:'INT',metadata:{scene_id:'three'}},
    {id:'vector',workspace_id:'farm',access:'PUB',metadata:{}},
  ];
  assert.deepEqual(visibleSatelliteLayers(layers,'farm').map(x=>x.id),['own','showcase']);
  assert.deepEqual(visibleSatelliteLayers(layers,'new-farm').map(x=>x.id),['showcase']);
});

test('preview requests include workspace credentials and abort on workspace switch',async()=>{
  const original=globalThis.fetch;
  try{
    api.setWorkspace('farm-a');
    let signal;
    globalThis.fetch=async(url,options)=>{
      assert.equal(url,'/api/satellites/layers/one/preview.png');
      assert.equal(options.headers.get('X-Workspace-ID'),'farm-a');
      assert.equal(options.credentials,'same-origin');
      signal=options.signal;
      return new Response(new Uint8Array([1,2,3]),{headers:{'Content-Type':'image/png'}});
    };
    const blob=await api.apiBlob('/satellites/layers/one/preview.png',new AbortController().signal);
    assert.equal(blob.type,'image/png');
    api.setWorkspace('farm-b');assert.equal(signal.aborted,true);
    globalThis.fetch=async()=>new Response('<html>upstream error</html>',{headers:{'Content-Type':'text/html'}});
    await assert.rejects(api.apiBlob('/image',new AbortController().signal),/Expected an image/);
    globalThis.fetch=async()=>new Response('{"detail":"Layer not found"}',{status:404,headers:{'Content-Type':'application/json'}});
    await assert.rejects(api.apiBlob('/image',new AbortController().signal),e=>e instanceof api.ApiError&&e.status===404);
  }finally{globalThis.fetch=original;api.setWorkspace(null)}
});
