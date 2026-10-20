import {test,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const {api,ApiError,setWorkspace,workspaceHeaders}=await import(pathToFileURL(join(process.env.AGRO_TEST_BUILD_DIR,'api.mjs')));
const {rememberWorkspace,restoreWorkspace}=await import(pathToFileURL(join(process.env.AGRO_TEST_BUILD_DIR,'workspaceSession.mjs')));
const originalFetch=globalThis.fetch,originalStorage=globalThis.localStorage;
const user={id:'user-a',workspace_id:'personal-a',workspace_role:'owner',role:'ANL'};
const team={...user,workspace_id:'team-a',workspace_role:'editor'};
const available=[{id:'personal-a'},{id:'team-a'}];
let storage,calls;
beforeEach(()=>{
  setWorkspace(null);storage=new Map();calls=[];
  globalThis.localStorage={getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)};
  globalThis.fetch=async(url,options)=>{
    calls.push({url,headers:options.headers,signal:options.signal});
    return new Response(JSON.stringify({user:team}),{status:200,headers:{'Content-Type':'application/json'}});
  };
});
after(()=>{globalThis.fetch=originalFetch;globalThis.localStorage=originalStorage;setWorkspace(null)});

test('restore remembered membership and scope subsequent requests',async()=>{
  rememberWorkspace(team);
  assert.deepEqual(await restoreWorkspace(user,available),team);
  await api('/probe');
  assert.equal(calls.length,2);
  assert.ok(calls.every(call=>call.headers.get('X-Workspace-ID')==='team-a'));
});

test('removed membership falls back without sending a stale workspace header',async()=>{
  rememberWorkspace(team);
  assert.deepEqual(await restoreWorkspace(user,[{id:'personal-a'}]),user);
  assert.equal(calls.length,0);
  assert.equal(workspaceHeaders()['X-Workspace-ID'],'personal-a');
});

test('preferences from another account cannot select its workspace',async()=>{
  rememberWorkspace({...team,id:'other-user'});
  assert.deepEqual(await restoreWorkspace(user,available),user);
  assert.equal(calls.length,0);
});

test('revocation between list and session check falls back on 403',async()=>{
  rememberWorkspace(team);
  globalThis.fetch=async()=>new Response(JSON.stringify({detail:'No membership'}),{status:403});
  assert.deepEqual(await restoreWorkspace(user,available),user);
  assert.equal(workspaceHeaders()['X-Workspace-ID'],'personal-a');
});

test('server failures propagate and restore consistent request context',async()=>{
  rememberWorkspace(team);
  globalThis.fetch=async()=>new Response(JSON.stringify({detail:'Unavailable'}),{status:503,headers:{'X-Request-ID':'failure-1'}});
  await assert.rejects(restoreWorkspace(user,available),e=>e instanceof ApiError&&e.status===503&&e.requestId==='failure-1');
  assert.equal(workspaceHeaders()['X-Workspace-ID'],'personal-a');
  assert.equal(storage.get('agro-workspace:user-a'),'team-a');
});

test('changing workspace aborts a pending request',async()=>{
  setWorkspace('personal-a');
  globalThis.fetch=(_url,options)=>new Promise((_resolve,reject)=>{
    options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')),{once:true});
  });
  const pending=api('/old-workspace-data');
  const rejection=assert.rejects(pending,{name:'AbortError'});
  setWorkspace('team-a');
  await rejection;
  assert.equal(workspaceHeaders()['X-Workspace-ID'],'team-a');
});

test('disabled browser storage does not prevent normal startup',async()=>{
  globalThis.localStorage={getItem(){throw new Error('Storage disabled')},setItem(){throw new Error('Storage disabled')}};
  assert.deepEqual(await restoreWorkspace(user,available),user);
  assert.equal(calls.length,0);
});

test('session identity changes are rejected',async()=>{
  rememberWorkspace(team);
  globalThis.fetch=async()=>new Response(JSON.stringify({user:{...team,id:'other-user'}}));
  await assert.rejects(restoreWorkspace(user,available),/Session changed/);
  assert.equal(workspaceHeaders()['X-Workspace-ID'],'personal-a');
});
