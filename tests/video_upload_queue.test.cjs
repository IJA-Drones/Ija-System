const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/static/js/video-upload-queue.js', 'utf8');
const ctx = {window:{}, document:{getElementById:()=>null}, crypto:require('node:crypto').webcrypto, Uint8Array, setInterval, clearInterval};
vm.runInNewContext(source, ctx);
const {createRunner, queueMessage, retryUpload, CHUNK_BYTES, CHUNK_IDLE_MS} = ctx.window.IjaVideoQueueCore;

function fixture() {
  const item = {id:'local',clientId:'c',osId:12,size:CHUNK_BYTES+1,name:'test.mp4',state:'waiting',progress:0};
  const items = new Map([[item.id,item]]), files = new Map([['local',{slice:(start,end)=>({size:end-start})}]]);
  const calls=[],completed=[],received=new Set(); let state='active',job=false,initCount=0;
  const store={
    list:async()=>[...items.values()].map(x=>({...x})),file:async id=>files.get(id),
    claim:async(id,owner,tab)=>{const x=items.get(id);if(x.owner&&x.owner!==owner&&x.tab!==tab)return false;Object.assign(x,{owner,tab});return true;},
    updateOwned:async(id,owner,patch)=>{if(items.get(id).owner===owner)Object.assign(items.get(id),patch);},
    renew:async()=>{},release:async(id,owner)=>{if(items.get(id).owner===owner)items.get(id).owner=null;},
    finish:async(id,owner,patch)=>{if(items.get(id).owner===owner){Object.assign(items.get(id),patch);files.delete(id);}},
  };
  const api={init:async()=>{initCount++;return {session_id:'session'};},
    status:async()=>({status:state,queue_position:2,job_id:job?'job':null,received_chunks:[...received],media_url:'/video',os_id:12}),
    chunk:async(x,index,blob,progress)=>{calls.push(index);received.add(index);progress(blob.size);},
    complete:async()=>{job=true;},
  };
  const runner=(owner='page1',tabId='tab')=>createRunner({store,api,owner,tabId,userId:'1',completed:p=>completed.push(p)});
  return {store,api,items,files,calls,completed,runner,received,setState:s=>{state=s;},get initCount(){return initCount;}};
}
async function step(r){await r.tick();while(r.running.size)await new Promise(resolve=>setImmediate(resolve));}

function chunkTransport() {
  const timers = new Map(), requests = new Set();
  let now = 0;
  const browser = {
    ...ctx, window: {},
    XMLHttpRequest: class {
      upload = {};
      open() {}
      setRequestHeader() {}
      send() {}
      abort() { this.onabort(); }
    },
    setTimeout(callback, delay) {
      const id = Symbol();
      timers.set(id, {callback, at: now + delay});
      return id;
    },
    clearTimeout(id) { timers.delete(id); },
  };
  vm.runInNewContext(source, browser);
  return {
    requests,
    send: (item, index, blob, progress) => browser.window.IjaVideoQueueCore.sendChunk({item, index, blob, progress, requests, csrfToken:'test'}),
    advance(ms) {
      now += ms;
      for (const [id, timer] of timers) {
        if (timer.at <= now) {
          timers.delete(id);
          timer.callback();
        }
      }
    },
  };
}

test('navigation resumes confirmed chunks and keeps the file until exact remote success',async()=>{
  const f=fixture(),first=f.runner();await step(first);assert.deepEqual(f.calls,[0]);assert(f.files.has('local'));
  first.stop();const next=f.runner('page2');await step(next);assert.deepEqual(f.calls,[0,1]);assert.equal(f.initCount,1);
  await step(next);await step(next);assert(f.files.has('local'));
  f.setState('success');await step(next);assert.equal(f.files.has('local'),false);assert.equal(f.completed[0].os_id,12);
});

test('a stalled request resumes from the parts confirmed by the server without new admission', async () => {
  const f = fixture(), transport = chunkTransport(), runner = f.runner();
  const send = f.api.chunk;
  f.api.chunk = (item, index, blob, progress) => index === 0
    ? transport.send(item, index, blob, progress) : send(item, index, blob, progress);
  const sending = step(runner);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(transport.requests.size, 1);
  // The part reached the server, but the browser never received the response.
  f.received.add(0);
  transport.advance(CHUNK_IDLE_MS);
  await sending;
  assert.equal(transport.requests.size, 0);
  assert.equal(f.items.get('local').state, 'paused');
  assert.equal(f.items.get('local').sessionId, 'session');
  assert(f.files.has('local'));
  f.items.get('local').nextAt = 0;
  await step(runner);
  assert.equal(f.initCount, 1);
  assert.deepEqual(f.calls, [1]);
});

test('a slow part can exceed the idle limit while byte progress continues', async () => {
  const transport = chunkTransport(), progress = [];
  const sending = transport.send({sessionId:'session'}, 0, {}, bytes => progress.push(bytes));
  const [xhr] = transport.requests;
  transport.advance(CHUNK_IDLE_MS - 1);
  xhr.upload.onprogress({loaded:1, lengthComputable:true});
  transport.advance(CHUNK_IDLE_MS - 1);
  assert.equal(transport.requests.size, 1);
  xhr.status = 200;
  xhr.responseText = '{"success":true}';
  xhr.onload();
  assert.equal((await sending).success, true);
  transport.advance(CHUNK_IDLE_MS);
  assert.deepEqual(progress, [1]);
  assert.equal(transport.requests.size, 0);
});

test('manual retry reuses a resumable session and only restarts a terminal failure', async () => {
  const item = {sessionId:'session', clientId:'original', completionRequested:false};
  const canceled = [];
  const api = {status: async () => ({status:'active'}), cancel: async sid => canceled.push(sid)};
  const resumed = {...item, ...await retryUpload(item, api)};
  assert.equal(resumed.sessionId, 'session');
  assert.equal(resumed.clientId, 'original');
  assert.deepEqual(canceled, []);

  api.status = async () => ({status:'error'});
  const restarted = await retryUpload(item, api);
  assert.deepEqual(canceled, ['session']);
  assert.equal(restarted.sessionId, null);
  assert.notEqual(restarted.clientId, 'original');
});

test('a handover never restarts a missing or failed session from zero', async () => {
  const f = fixture();
  const item = f.items.get('local');
  Object.assign(item, {sessionId:'existing', resumed:true});
  const missing = Object.assign(new Error('Sessão perdida'), {status:404, code:'video_upload_session_missing'});
  f.api.status = async () => {throw missing;};
  await step(f.runner());
  assert.equal(item.state, 'error');
  assert.equal(f.initCount, 0);
  await assert.rejects(retryUpload(item, f.api), /Sessão perdida/);
  await assert.rejects(retryUpload(item, {
    status: async () => ({status:'error', error:'Envio encerrado'}),
    cancel: async () => assert.fail('A retomada não deve descartar a sessão antiga'),
  }), /Envio encerrado/);
  assert(f.files.has(item.id));
});

test('waiting message is exact and a waiter sends no bytes',async()=>{
  const f=fixture();f.setState('waiting');await step(f.runner());assert.deepEqual(f.calls,[]);
  assert.equal(f.items.get('local').message,'Seu vídeo está na posição 2 da fila. O envio começará automaticamente quando houver uma vaga. Você pode continuar usando o Sistema. Mantenha o Sistema aberto.');
  assert.equal(f.items.get('local').message,queueMessage(2));assert(f.files.has('local'));
});

test('a second video for the same account displays the admission reason', async () => {
  const f = fixture();
  const message = 'Este vídeo começa depois do envio atual desta conta. Mantenha o Sistema aberto.';
  f.api.status = async () => ({status:'waiting', queue_position:1, message});
  await step(f.runner());
  assert.equal(f.items.get('local').message, message);
  assert.deepEqual(f.calls, []);
});

test('a missing session during the completion request stops automatic replay', async () => {
  const f = fixture();
  f.received.add(0);
  f.received.add(1);
  f.api.complete = async () => {throw Object.assign(new Error('missing'), {status:404, code:'video_upload_session_missing'});};
  const runner = f.runner();
  await step(runner);
  await step(runner);
  assert.equal(f.items.get('local').state, 'error');
  assert.equal(f.items.get('local').sessionId, 'session');
  assert.equal(f.initCount, 1);
  assert(f.files.has('local'));
});

test('uncertain completion polls the same session instead of creating a replacement job',async()=>{
  const f=fixture();f.received.add(0);f.received.add(1);const complete=f.api.complete;let attempts=0;
  f.api.complete=async()=>{attempts++;await complete();throw new Error('network after acceptance');};
  const r=f.runner();await step(r);assert.equal(f.items.get('local').state,'paused');f.items.get('local').nextAt=0;
  await step(r);assert.equal(attempts,1);assert.equal(f.initCount,1);assert.equal(f.items.get('local').state,'processing');assert(f.files.has('local'));
});

test('server failure retains the original and stops automatic retries',async()=>{
  const f=fixture();f.setState('error');const r=f.runner();await step(r);await step(r);
  assert.equal(f.items.get('local').state,'error');assert(f.files.has('local'));assert.deepEqual(f.calls,[]);
});

test('two tabs cannot concurrently own the same local file',async()=>{
  const f=fixture();let unblock;const gate=new Promise(resolve=>unblock=resolve);const chunk=f.api.chunk;
  f.api.chunk=async(...args)=>{await gate;return chunk(...args);};
  const one=f.runner(),two=f.runner('page2','other-tab');await one.tick();await new Promise(resolve=>setImmediate(resolve));await two.tick();
  assert.equal(two.running.size,0);unblock();while(one.running.size)await new Promise(resolve=>setImmediate(resolve));assert.deepEqual(f.calls,[0]);
});

for(const status of [401,403,409,413])test(`HTTP ${status} preserves file and requests attention`,async()=>{
  const f=fixture();f.api.chunk=async()=>{throw Object.assign(new Error('denied'),{status});};await step(f.runner());
  assert.equal(f.items.get('local').state,'error');assert(f.files.has('local'));
});

test('bulk admission preserves local selection order despite varying request times',async()=>{
  const f=fixture(),order=[];
  f.items.clear();
  // Deliberately emulate IndexedDB's primary-key order, not selection order.
  for(const n of [6,4,2,5,3,1]) {
    f.items.set(String(n),{id:String(n),clientId:String(n),osId:n,size:1,state:'waiting',localOrder:n});
    f.files.set(String(n),{slice:()=>({size:1})});
  }
  let concurrentInit=0,maxInit=0;
  f.api.init=async item=>{concurrentInit++;maxInit=Math.max(maxInit,concurrentInit);await new Promise(resolve=>setTimeout(resolve,item.osId===4?15:1));order.push(item.osId);concurrentInit--;return {session_id:String(item.osId)};};
  f.api.status=async()=>({status:'waiting',queue_position:1});
  await step(f.runner());
  assert.deepEqual(order,[1,2,3,4,5,6]);assert.equal(maxInit,1);
});

test('an unverified success never deletes the local source',async()=>{
  const f=fixture();f.api.status=async()=>({status:'success',os_id:999,media_url:'/old-video'});
  await step(f.runner());assert(f.files.has('local'));assert.equal(f.items.get('local').state,'error');
});

test('a vanished session after requesting completion requires review instead of automatic replay',async()=>{
  const f=fixture();f.items.get('local').sessionId='existing';f.items.get('local').completionRequested=true;
  f.api.status=async()=>{throw Object.assign(new Error('missing'),{status:404,code:'video_upload_session_missing'});};
  await step(f.runner());assert.equal(f.items.get('local').state,'error');assert.equal(f.initCount,0);assert(f.files.has('local'));
});
