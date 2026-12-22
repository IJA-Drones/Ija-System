const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/static/js/azul-companion.js', 'utf8');
class Element {
  constructor() { this.children=[]; this.dataset={}; this.events={}; this.style={}; this.hidden=false; this.textContent=''; this.classList={add(){},remove(){}}; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children=items; }
  addEventListener(name, fn) { this.events[name]=fn; }
  setAttribute(name, value) { this[name]=value; }
  focus() {}
  getClientRects() { return [1]; }
}
function setup(fetcher, audioSupported=true, guideSteps=null, offerChanges={}, identity={soundEnabled:'1'}) {
  const root=new Element();root.dataset.csrf='csrf-test';
  Object.assign(root.dataset,identity);
  const keys=['.azul-panel','[data-guide]','[data-voice-status]','[data-guide-config]',
    '[data-guide-progress]','[data-guide-title]','[data-guide-body]','[data-guide-prev]',
    '[data-guide-next]','[data-guide-links]','[data-guide-audio]','[data-guide-question]','[data-guide-close]'];
  const parts=Object.fromEntries(keys.map(key=>[key,new Element()]));
  const offer={url:'/api/azul/voz',token:'signed-server-text',...offerChanges};
  parts['[data-guide]'].hidden=true;
  parts['[data-guide-config]'].textContent=JSON.stringify(guideSteps || [
    {title:'Comece',body:'Escolha um recurso.',links:[{label:'Permitido',url:'/admin'},{label:'Inválido',url:'//evil.test'}],speech:offer,question:'Meus acessos?',intent:'access_overview'},
    {title:'Continue',body:'Confira os detalhes.',links:[],speech:{...offer,token:'another-step'}}
  ]);
  const opener=new Element(),sent=[],requests=[],revoked=[];
  root.querySelector=selector=>parts[selector];
  root.querySelectorAll=selector=>selector==='[data-guide-open]'?[opener]:[];
  root.dispatchEvent=event=>{sent.push(event);root.events[event.type]?.(event);};
  const audioInstances=[],played=[];
  class Audio {
    constructor(url) { this.src=url;this.paused=false;audioInstances.push(this); }
    async play() { played.push(this.src);this.onplaying?.(); }
    pause() { this.paused=true; }
  }
  const bubble=new Element();
  const context={
    document:{querySelectorAll:selector=>selector==='[data-azul-help]'?[root]:selector==='.azul-speak'?bubble.children:[],createElement:()=>new Element(),addEventListener(){}},
    window:{location:{origin:'https://system.test'},addEventListener(){}},
    URL:class extends URL {static createObjectURL(blob){return 'blob:audio-'+(blob.track || requests.length);}static revokeObjectURL(url){revoked.push(url);}},
    Audio:audioSupported?Audio:undefined,AbortController,setTimeout,clearTimeout,
    CustomEvent:class {constructor(type,options={}){this.type=type;this.detail=options.detail;}},
    fetch:async(url,options)=>{requests.push({url,...options});return fetcher(url,options);}
  };
  vm.runInNewContext(source,context);
  const statuses=[];
  root.azulCompanion.attachSpeech(bubble,offer,undefined,message=>statuses.push(message));
  return {root,parts,opener,sent,requests,revoked,audioInstances,played,bubble,button:bubble.children[0],statuses,window:context.window};
}
const audioResponse=()=>({ok:true,headers:{get:()=> 'audio/wav'},blob:async()=>({size:120})});

const settle=()=>new Promise(resolve=>setImmediate(resolve));
function deferred() {
  let resolve;
  const promise=new Promise(done=>{resolve=done;});
  return {promise,resolve};
}
function briefing(t,count=2) {
  const parts=['signed-first','signed-second','signed-third'].slice(0,count);
  const pending=parts.map(deferred);
  const env=setup((url,{body})=>pending[parts.indexOf(JSON.parse(body).token)]?.promise,
    true,null,{token:'full',parts});
  env.bubble.textContent='No Kanban, 4 de 5 tarefas concluídas.';
  t.after(()=>{
    env.root.azulCompanion.clear();
    pending.forEach(item=>item.resolve(audioResponse()));
  });
  return {...env,
    async click(){env.button.events.click();await settle();},
    async reply(index,response){
      const blob={size:120,track:parts[index],arrayBuffer:async()=>new ArrayBuffer(120)};
      pending[index].resolve(response || {...audioResponse(),blob:async()=>blob});
      await settle();
    },
    async end(){
      const current=env.audioInstances.at(-1);
      assert.ok(current,'a section must be playing before it can end');
      current.onended();
      await settle();
    },
    events(){return env.sent.map(event=>event.type).filter(type=>type.startsWith('azul:voice-'));}
  };
}

test('a briefing plays the first ready section, keeps order and replays all three from memory',async t=>{
  const env=briefing(t,3);
  assert.equal(env.requests.length,0);
  await env.click();
  assert.deepEqual(env.requests.map(r=>JSON.parse(r.body)),[{token:'signed-first'},{token:'signed-second'}]);
  await env.reply(0);
  assert.deepEqual(env.played,['blob:audio-signed-first']);
  assert.deepEqual(env.events(),['azul:voice-started']);
  // The final section can be ready before the middle one. Never skip ahead.
  await env.reply(2);
  await env.end();
  assert.equal(env.played.length,1);
  assert.deepEqual(env.events(),['azul:voice-started']);
  await env.reply(1);
  const order=['blob:audio-signed-first','blob:audio-signed-second','blob:audio-signed-third'];
  assert.deepEqual(env.played,order.slice(0,2));
  await env.end();
  assert.deepEqual(env.played,order);
  await env.end();
  assert.deepEqual(env.events(),['azul:voice-started','azul:voice-ended']);
  assert.equal(env.button['aria-pressed'],'false');
  await env.click();
  for(const part of order) {
    assert.equal(env.played.at(-1),part);
    await env.end();
  }
  assert.deepEqual(env.played,[...order,...order]);
  assert.deepEqual(env.events(),['azul:voice-started','azul:voice-ended','azul:voice-started','azul:voice-ended']);
  assert.deepEqual(env.requests.map(r=>JSON.parse(r.body)),[{token:'signed-first'},{token:'signed-second'},{token:'signed-third'}]);
  for(const request of env.requests){
    assert.equal(request.url,'/api/azul/voz');
    assert.equal(request.method,'POST');
    assert.equal(request.headers['X-CSRFToken'],'csrf-test');
  }
});

test('a busy worker retries the next part once after the first is ready',async t=>{
  const first=deferred();
  let attempts=0;
  const env=setup((url,{body})=>{
    if(JSON.parse(body).token==='first') return first.promise;
    if(++attempts===1) return {ok:false,status:503,json:async()=>({code:'voice_busy'})};
    return audioResponse();
  },true,null,{parts:['first','second']});
  t.after(()=>env.root.azulCompanion.clear());
  const clicked=env.button.events.click();
  await settle();
  assert.equal(attempts,1);
  first.resolve(audioResponse());
  await clicked;
  await settle();
  assert.equal(attempts,2);
  env.audioInstances[0].onended();
  await settle();
  assert.equal(env.played.length,2);
});

test('stopping a briefing aborts the next section and ignores late audio',async t=>{
  const env=briefing(t);
  await env.click();
  await env.reply(0);
  assert.equal(env.played.length,1);
  const first=env.audioInstances[0];
  await env.click();
  assert.equal(first.paused,true);
  assert.equal(env.requests[1].signal.aborted,true);
  await env.reply(1);
  first.onended?.();
  await settle();
  assert.equal(env.played.length,1);
  assert.equal(env.root.dataset.droneState,'idle');
  assert.deepEqual(env.events(),['azul:voice-started']);
});

test('a late permission check cannot start a dismissed briefing',async t=>{
  const env=briefing(t),permission=deferred();
  env.root.azulAudioPolicy={check:()=>permission.promise};
  await env.click();
  assert.equal(env.requests.length,0);
  env.root.azulCompanion.stopVoice();
  permission.resolve(true);
  await settle();
  assert.equal(env.requests.length,0);
  assert.equal(env.played.length,0);
  assert.equal(env.root.dataset.droneState,'idle');
});

test('stopping during Web Audio decoding prevents a late briefing from starting',async t=>{
  const env=briefing(t),decoded=deferred();
  let decoding=false,started=false;
  env.root.azulCompanion.useAudioContext({
    state:'running',
    decodeAudioData(){decoding=true;return decoded.promise;},
    createBufferSource(){return {connect(){},start(){started=true;}};}
  });
  await env.click();
  await env.reply(0);
  assert.equal(decoding,true);
  env.root.azulCompanion.stopVoice();
  decoded.resolve({});
  await env.reply(1);
  assert.equal(started,false);
  assert.equal(env.played.length,0);
  assert.deepEqual(env.events(),[]);
});

test('a suspended Web Audio context falls back to audible playback',async t=>{
  const env=briefing(t);
  env.window.AudioContext=class {
    state='suspended';
    async resume(){throw new Error('Blocked');}
    async close(){}
  };
  await env.click();
  await env.reply(0);
  assert.deepEqual(env.played,['blob:audio-signed-first']);
  assert.deepEqual(env.events(),['azul:voice-started']);
});

for(const playing of [false,true]) test('a later error is shown only after the current section ends (prefetched='+playing+')',async t=>{
  const env=briefing(t);
  await env.click();
  await env.reply(0);
  if(!playing) await env.end();
  await env.reply(1,{ok:false,status:503,json:async()=>({error:'Áudio indisponível.'})});
  if(playing){
    assert.equal(env.audioInstances[0].paused,false);
    assert.equal(env.statuses.includes('Áudio indisponível.'),false);
    assert.deepEqual(env.events(),['azul:voice-started']);
    await env.end();
  }
  assert.equal(env.statuses.at(-1),'Áudio indisponível.');
  assert.equal(env.bubble.textContent,'No Kanban, 4 de 5 tarefas concluídas.');
  assert.equal(env.played.length,1);
  assert.equal(env.requests.length,2);
  assert.equal(env.root.dataset.droneState,'idle');
  assert.deepEqual(env.events(),['azul:voice-started','azul:voice-error']);
});

for(const playing of [false,true]) test('a forbidden prefetched section revokes sound while the first is '+(playing?'playing':'pending'),async t=>{
  const env=briefing(t);
  env.root.azulAudioPolicy={check:async()=>true,revoke(){
    env.root.dataset.soundEnabled='0';
    env.root.azulCompanion.clearAudio();
    env.root.dispatchEvent({type:'azul:sound-changed'});
  }};
  await env.click();
  if(playing) await env.reply(0);
  assert.equal(env.played.length,playing?1:0);
  await env.reply(1,{ok:false,status:403,json:async()=>({code:'audio_forbidden'})});
  assert.equal(env.button.style.display,'none');
  if(playing) assert.equal(env.audioInstances[0].paused,true);
  else {
    assert.equal(env.requests[0].signal.aborted,true);
    await env.reply(0);
    assert.equal(env.played.length,0);
  }
  assert.equal(env.bubble.textContent,'No Kanban, 4 de 5 tarefas concluídas.');
  assert.equal(env.sent.some(event=>event.type==='azul:access-changed'),false);
  assert.equal(env.root.dataset.droneState,'idle');
});

test('without explicit sound access, even an old signed offer cannot add a chat or guide button',()=>{
  for(const identity of [{}, {soundEnabled:'0'}, {soundEnabled:'0',portalChat:''}]){
    const url='portalChat' in identity ? '/portal-cidadao/voz' : '/api/azul/voz';
    const env=setup(audioResponse,true,null,{url},identity);
    assert.equal(env.button,undefined);
    env.opener.events.click();
    assert.equal(env.parts['[data-guide-audio]'].children.length,0);
    assert.equal(env.parts['[data-guide-body]'].textContent,'Escolha um recurso.');
  }
});

test('voice-only denial on the portal removes playback without invalidating text access',async()=>{
  const env=setup(async()=>({ok:false,status:403,json:async()=>({code:'audio_forbidden'})}),
    true,null,{url:'/portal-cidadao/voz'},{portalChat:'',soundEnabled:'1'});
  env.root.azulAudioPolicy={check:async()=>true,revoke(){
    env.root.dataset.soundEnabled='0';
    env.root.azulCompanion.clearAudio();
    env.root.dispatchEvent({type:'azul:sound-changed'});
  }};
  await env.button.events.click();
  assert.equal(env.button.style.display,'none');
  assert.equal(env.sent.some(event=>event.type==='azul:access-changed'),false);
  await env.button.events.click();
  assert.equal(env.requests.length,1);
});

test('no audio is requested automatically; explicit playback animates and can replay from memory',async()=>{
  const env=setup(async()=>audioResponse());
  assert.equal(env.requests.length,0);
  await env.button.events.click();
  assert.equal(env.root.dataset.droneState,'speak');
  assert.equal(env.sent.at(-1).type,'azul:voice-started');
  assert.equal(env.button.textContent,'Parar áudio');
  assert.equal(env.requests[0].headers['X-CSRFToken'],'csrf-test');
  assert.deepEqual(JSON.parse(env.requests[0].body),{token:'signed-server-text'});
  await env.button.events.click();
  assert.equal(env.audioInstances[0].paused,true);
  assert.equal(env.root.dataset.droneState,'idle');
  await env.button.events.click();
  assert.equal(env.requests.length,1);
  env.root.azulCompanion.clear();
  assert.ok(env.revoked.includes('blob:audio-1'));
});

test('clearing while generation is pending aborts it and prevents late playback',async()=>{
  let resolve;
  const env=setup(()=>new Promise(done=>{resolve=done;}));
  const pending=env.button.events.click();
  assert.equal(env.root.dataset.droneState,'think');
  env.root.azulCompanion.clear();
  assert.equal(env.requests[0].signal.aborted,true);
  resolve(audioResponse());
  await pending;
  assert.equal(env.audioInstances.length,0);
  assert.equal(env.root.dataset.droneState,'idle');
});

test('pressing stop during a voice conversation ends playback without restarting the same audio',async()=>{
  const env=setup(async()=>audioResponse());
  await env.button.events.click();
  let stopped=false;
  env.root.azulVoice={isActive:()=>true,stop(){stopped=true;env.root.azulCompanion.stopVoice();}};
  await env.button.events.click({isTrusted:true});
  assert.equal(stopped,true);
  assert.equal(env.audioInstances[0].paused,true);
  assert.equal(env.audioInstances.length,1);
  assert.equal(env.requests.length,1);
});

test('guide navigation stops narration and questions retain the explicit intent',async()=>{
  const env=setup(async()=>audioResponse());
  env.opener.events.click();
  assert.equal(env.parts['[data-guide]'].hidden,false);
  assert.equal(env.parts['[data-guide-progress]'].textContent,'1 de 2');
  assert.equal(env.parts['[data-guide-links]'].children.length,1);
  await env.parts['[data-guide-audio]'].children[0].events.click();
  env.parts['[data-guide-next]'].events.click();
  assert.equal(env.audioInstances[0].paused,true);
  assert.equal(env.parts['[data-guide-progress]'].textContent,'2 de 2');
  env.parts['[data-guide-prev]'].events.click();
  env.parts['[data-guide-question]'].events.click();
  assert.equal(env.parts['[data-guide]'].hidden,true);
  const request=env.sent.find(event=>event.type==='azul:ask');
  assert.equal(request.detail.message,'Meus acessos?');
  assert.equal(request.detail.intent,'access_overview');
});

test('guide links preserve form anchors and mobile routes while rejecting external URLs',()=>{
  const env=setup(async()=>audioResponse(),true,[{
    title:'Caminhos do cidadão',body:'Escolha o formulário.',links:[
      {label:'Foco no aplicativo',url:'/m/?preview=1#relatar-foco'},
      {label:'Saúde no aplicativo',url:'/m/#caso-suspeito'},
      {label:'Relato no portal',url:'/portal-cidadao#portal-relato'},
      {label:'Externo',url:'https://evil.test/'},
      {label:'Protocolo relativo',url:'//evil.test/'},
      {label:'Barra invertida',url:'/\\evil.test/'}
    ]
  }]);
  env.opener.events.click();
  assert.deepEqual(env.parts['[data-guide-links]'].children.map(link=>link.href),[
    '/m/?preview=1#relatar-foco','/m/#caso-suspeito','/portal-cidadao#portal-relato'
  ]);
});

test('completing the guide returns to the conversation and reopening starts at the first step',()=>{
  const env=setup(async()=>audioResponse());
  env.opener.events.click();
  assert.equal(env.parts['[data-guide-prev]'].disabled,true);
  env.parts['[data-guide-next]'].events.click();
  assert.equal(env.parts['[data-guide-next]'].textContent,'Concluir');
  env.parts['[data-guide-next]'].events.click();
  assert.equal(env.parts['[data-guide]'].hidden,true);
  assert.equal(env.root.dataset.guideOpen,undefined);
  env.opener.events.click();
  assert.equal(env.parts['[data-guide-progress]'].textContent,'1 de 2');
  env.parts['[data-guide-close]'].events.click();
  assert.equal(env.parts['[data-guide]'].hidden,true);
});

test('revoked access ends narration instead of playing an error response',async()=>{
  const env=setup(async()=>({ok:false,status:409,json:async()=>({code:'access_changed'})}));
  env.root.events['azul:access-changed']=()=>env.root.azulCompanion.clear();
  await env.button.events.click();
  assert.equal(env.audioInstances.length,0);
  assert.equal(env.root.dataset.droneState,'idle');
  assert.ok(env.sent.some(event=>event.type==='azul:access-changed'));
});

test('unsupported audio leaves the guide and text controls usable',()=>{
  const env=setup(async()=>audioResponse(),false);
  assert.equal(env.button,undefined);
  env.opener.events.click();
  assert.equal(env.parts['[data-guide]'].hidden,false);
  env.parts['[data-guide-next]'].events.click();
  assert.equal(env.parts['[data-guide-progress]'].textContent,'2 de 2');
});

test('a reviewed recording uses a static GET and is reused with a renewed speech token',async()=>{
  const clip='/static/audio/azul-falas/'+'a'.repeat(64)+'.wav?v='+'b'.repeat(12);
  const env=setup(async()=>({...audioResponse(),headers:{get:()=> 'audio/x-wav'}}),true,null,{clip});
  await env.button.events.click();env.root.azulCompanion.stopVoice();
  const entry=new Element();
  const renewed=env.root.azulCompanion.attachSpeech(entry,{url:'/api/azul/voz',token:'renewed-token',clip});
  await renewed.events.click();
  assert.equal(env.requests.length,1);assert.equal(env.requests[0].url,clip);assert.equal(env.requests[0].method,undefined);
  assert.equal(env.root.dataset.droneState,'speak');
});

test('an arbitrary recording URL cannot bypass the signed voice endpoint',async()=>{
  const env=setup(async()=>audioResponse(),true,null,{clip:'https://example.test/private.wav'});
  await env.button.events.click();
  assert.equal(env.requests[0].url,'/api/azul/voz');assert.equal(env.requests[0].method,'POST');
});

test('a missing recording leaves text available and does not silently spend a new generation',async()=>{
  const clip='/static/audio/azul-falas/'+'a'.repeat(64)+'.wav';
  const env=setup(async()=>({ok:false,status:404,json:async()=>({})}),true,null,{clip});
  await env.button.events.click();
  assert.equal(env.requests.length,1);assert.equal(env.requests[0].url,clip);
  assert.equal(env.audioInstances.length,0);assert.equal(env.root.dataset.droneState,'idle');
  assert.ok(env.sent.some(event=>event.type==='azul:voice-error'));
});


test('switching profile bypasses a recording and cached audio from the previous voice',async()=>{
  const clip='/static/audio/azul-falas/'+'a'.repeat(64)+'.wav';
  const env=setup(async()=>audioResponse(),true,null,{profile:'reyna',clip});
  env.root.dataset.voiceProfile='reyna';
  await env.button.events.click();
  assert.equal(env.requests[0].url,clip);
  env.root.azulCompanion.stopVoice();
  env.root.dataset.voiceProfile='jett';
  await env.button.events.click();
  assert.equal(env.requests[1].url,'/api/azul/voz');
  assert.equal(JSON.parse(env.requests[1].body).token,'signed-server-text');
  env.root.azulCompanion.clear();
});


test('a softer revision of the same voice never replays the previous style recording',async()=>{
  const clip='/static/audio/azul-falas/'+'a'.repeat(64)+'.wav';
  const env=setup(async()=>audioResponse(),true,null,{profile:'jett',style:'azul-ptbr-jett-v1',clip});
  env.root.dataset.voiceProfile='jett'; env.root.dataset.voiceStyle='azul-ptbr-jett-v2';
  await env.button.events.click();
  assert.equal(env.requests[0].url,'/api/azul/voz');
  env.root.azulCompanion.clear();
});
