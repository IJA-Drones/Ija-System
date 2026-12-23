const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/js/azul-voice-chat.js','utf8');
class Element {
 constructor(){this.events={};this.dataset={};this.hidden=false;this.textContent='';}
 addEventListener(name,fn){this.events[name]=fn;}
 setAttribute(name,value){this[name]=value;}
 dispatchEvent(event){this.events[event.type]?.(event);}
 focus(){}
}
function setup({fetcher,permission,identity={},nativeVoice,storage,page='/azul',referrer='https://ija.test/azul',
  permissionState='granted',resumeAudio,navType='navigate',clock=1000000}={}){
 const root=new Element(),controls=new Element(),mic=new Element(),label=new Element(),action=new Element(),status=new Element(),dictate=new Element(),input=new Element();input.value='';input.maxLength=1500;
 const call=new Element(),callTitle=new Element(),callDescription=new Element(),callAction=new Element(),callActionLabel=new Element(),callEnd=new Element(),callResume=new Element();call.hidden=true;callResume.hidden=true;
 const muteControl=new Element(),muteButton=new Element(),muteLabel=new Element(),muteStatus=new Element();
 muteControl.hidden=muteStatus.hidden=true;
 call.querySelector=key=>({'[data-call-title]':callTitle,'[data-call-description]':callDescription,'[data-call-action]':callAction,'[data-call-action-label]':callActionLabel,'[data-call-end]':callEnd,'[data-call-resume]':callResume,
  '[data-call-mute-control]':muteControl,'[data-call-mute]':muteButton,'[data-call-mute-label]':muteLabel,'[data-call-mute-status]':muteStatus}[key]);
 root.dataset={transcribeUrl:'/portal-cidadao/transcrever',token:'session-token',csrf:'csrf',...identity};
 root.querySelector=key=>key==='[data-voice-controls]'?controls:key==='[data-compose-input]'?input:key==='[data-voice-call]'?call:key==='[data-azul-navigation]'?identity.navigation:null;
 controls.querySelector=key=>({'[data-microphone]':mic,'[data-dictate]':dictate,'[data-voice-action]':action,'[data-microphone-status]':status}[key]);
 mic.querySelector=()=>label;
 const tracks=[],nodes=[],contexts=[],sources=[],clips=[],requests=[],sent=[],timers=new Map(),documentEvents={},windowEvents={};let now=0,nextTimer=0;
 root.azulCompanion={listening(){},thinking(){},speaking(){},stopVoice(){},closeGuide(){},useAudioContext(){}};
 const originalDispatch=root.dispatchEvent.bind(root);root.dispatchEvent=event=>{sent.push(event);originalDispatch(event);};
 class AudioContext {
  constructor(){this.sampleRate=48000;this.state='suspended';contexts.push(this);}
  async resume(){if(resumeAudio) await resumeAudio({tracks,contexts});this.state='running';}
  async close(){this.closed=true;}
  async decodeAudioData(bytes){return bytes;}
  createBufferSource(){const source={connect(){},disconnect(){},start(){},stop(){this.stopped=true;}};sources.push(source);return source;}
  createMediaStreamSource(){return{connect(){},disconnect(){}};}
  createGain(){return{gain:{value:0},connect(){},disconnect(){}};}
  createScriptProcessor(){const node={connect(){},disconnect(){}};nodes.push(node);return node;}
 }
 const media={getUserMedia:async()=>{
  if(permission)return permission();
  const track={readyState:'live',stop(){this.readyState='ended';}};tracks.push(track);
  return{getTracks:()=>[track]};
 }};
 const document={hidden:false,referrer,querySelectorAll:key=>key==='[data-azul-help]'?[root]:[],addEventListener:(name,fn)=>documentEvents[name]=fn};
 const window={AudioContext,AzulNativeVoice:nativeVoice,location:new URL(page,'https://ija.test'),addEventListener:(name,fn)=>windowEvents[name]=fn};
 window.top=window;
 vm.runInNewContext(source,{
  document,window,sessionStorage:storage,URL,Date:{now:()=>clock+now},
  navigator:{mediaDevices:media,permissions:{query:async()=>({state:permissionState})}},
  performance:{now:()=>now,getEntriesByType:()=>[{type:navType}]},
  Float32Array,DataView,ArrayBuffer,Blob,AbortController,
  Event:class{constructor(type){this.type=type;}},
  CustomEvent:class{constructor(type,opts={}){this.type=type;this.detail=opts.detail;}},
  setTimeout:(fn,ms)=>{timers.set(++nextTimer,{fn,ms});return nextTimer;},clearTimeout:id=>timers.delete(id),
  fetch:async(url,opts)=>{if(url.startsWith('/static/audio/')){clips.push(url);return{ok:true,arrayBuffer:async()=>new ArrayBuffer(100)};}requests.push({url,...opts});return fetcher?fetcher(url,opts):{ok:true,json:async()=>({text:'Qual seu nome?'})};}
 });
 function feed(value=0.1,milliseconds=50){now+=milliseconds;const samples=new Float32Array(2048).fill(value);nodes.at(-1).onaudioprocess?.({inputBuffer:{getChannelData:()=>samples}});}
 return{root,mic,dictate,input,action,status,call,callTitle,callDescription,callAction,callActionLabel,callEnd,callResume,
  muteControl,muteButton,muteLabel,muteStatus,tracks,nodes,contexts,sources,clips,requests,sent,timers,documentEvents,windowEvents,window,document,feed};
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));
async function start(env){await env.mic.events.click();await settle();assert.equal(env.root.dataset.voiceState,'speaking');env.sources.at(-1).onended();[...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();assert.equal(env.root.dataset.voiceState,'listening');}
function speak(env){feedBlocks(env,10,.1);feedBlocks(env,36,0);}

test('microphone is opt-in; a bounded WAV goes to transcription and then to the normal chat',async()=>{
 const env=setup();assert.equal(env.tracks.length,0);assert.equal(env.requests.length,0);assert.equal(env.call.hidden,true);
 await start(env);assert.equal(env.call.hidden,false);assert.equal(env.callTitle.textContent,'Estou ouvindo');
 speak(env);await settle();
 assert.equal(env.requests.length,1);assert.equal(env.requests[0].headers['X-Portal-Chat-Token'],'session-token');
 assert.equal(env.requests[0].headers['X-Azul-Navigation'],undefined);
 const bytes=Buffer.from(await env.requests[0].body.arrayBuffer());
 assert.equal(bytes.subarray(0,4).toString(),'RIFF');assert.equal(bytes.readUInt32LE(24),16000);
 const ask=env.sent.find(event=>event.type==='azul:ask');assert.deepEqual({...ask.detail},{message:'Qual seu nome?',voice:true});
 assert.equal(env.tracks[0].readyState,'ended');env.root.azulVoice.stop();
});

test('silence ends listening without transcription tokens',async()=>{
 const env=setup();await start(env);
 const silence=[...env.timers.values()].find(timer=>timer.ms===8000);silence.fn();
 assert.equal(env.requests.length,0);assert.equal(env.tracks[0].readyState,'ended');assert.equal(env.root.azulVoice.isActive(),false);
});

test('dictation fills the writing field for review without asking the chat or generating a spoken answer',async()=>{
 const env=setup();env.input.value='Olá.';
 env.dictate.events.click();await settle();assert.equal(env.root.dataset.voiceMode,'dictation');
 assert.equal(env.call.hidden,true);assert.equal(env.root.dataset.voiceCallOpen,'0');
 speak(env);await settle();
 assert.equal(env.input.value,'Olá. Qual seu nome?');
 assert.equal(env.sent.some(event=>event.type==='azul:ask'),false);
 assert.equal(env.requests.length,1);assert.equal(env.root.azulVoice.isActive(),false);
});

test('a short spoken answer such as sim is not discarded as silence',async()=>{
 const env=setup();await start(env);
 for(let i=0;i<5;i++)env.feed(.1);env.feed(0,1200);await settle();
 assert.equal(env.requests.length,1);env.root.azulVoice.stop();
});

test('an unrelated or ambiguous reply plays a fixed scope reminder without paid narration and resumes listening',async()=>{
 for(const mode of ['blocked','clarify']){
  const env=setup();await start(env);speak(env);await settle();let played=false;
  env.root.dispatchEvent({type:'azul:reply',detail:{mode,speechButton:{click(){played=true;}}}});
  await settle();assert.equal(played,false);assert.equal(env.root.azulVoice.isActive(),true);assert.equal(env.clips.at(-1),'/static/audio/azul-escopo-chamada.wav');
  assert.equal(env.root.dataset.voiceState,'speaking');assert.ok(env.tracks.every(track=>track.readyState==='ended'));
  env.sources.at(-1).onended();[...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
  assert.equal(env.root.dataset.voiceState,'listening');env.root.azulVoice.stop();
 }
});

test('the internal call shows the recognized command and keeps the choice visible for the next turn',async()=>{
 const identity={agentId:'azul',transcribeUrl:'/api/azul/transcrever',token:'',chatKey:'dev',navigation:true};
 const env=setup({identity,fetcher:async()=>({ok:true,json:async()=>({text:'Abre clientes'})})});
 await start(env);
 assert.match(env.callDescription.textContent,/abrir uma tela/);
 speak(env);await settle();
 assert.equal(env.callDescription.textContent,'Abre clientes');
 assert.equal(env.requests[0].headers['X-Azul-Chat-Key'],'dev');
 assert.equal(env.requests[0].headers['X-Azul-Navigation'],'1');
 const question='Qual tela você quer abrir? Clientes da Prefeitura ou do Agro?';
 let played=false;
 env.root.dispatchEvent({type:'azul:reply',detail:{mode:'navigation',navigationQuestion:question,speechButton:{click(){played=true;}}}});
 assert.equal(played,true);
 assert.equal(env.callDescription.textContent,question);
 env.root.dispatchEvent({type:'azul:voice-started'});
 env.root.dispatchEvent({type:'azul:voice-ended'});
 [...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.callDescription.textContent,question);
 env.callEnd.events.click();
 assert.notEqual(env.callDescription.textContent,question);
});

test('a normal spoken response starts playback and resumes listening after it ends',async()=>{
 const env=setup();await start(env);speak(env);await settle();let played=0;
 env.root.dispatchEvent({type:'azul:reply',detail:{mode:'local',speechButton:{click(){played++;}}}});
 assert.equal(played,1);assert.equal(env.root.dataset.voiceState,'preparing');assert.equal(env.callActionLabel.textContent,'Falar agora');
 env.root.dispatchEvent({type:'azul:voice-started'});assert.equal(env.root.dataset.voiceState,'speaking');
 env.root.dispatchEvent({type:'azul:voice-ended'});[...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
 assert.equal(env.root.dataset.voiceState,'listening');assert.equal(env.tracks.length,3);
 env.root.azulVoice.stop();assert.ok(env.tracks.every(track=>track.readyState==='ended'));
});

test('a call opens with a spoken greeting, keeps capture off during playback and supports interruption',async()=>{
 const env=setup();await env.mic.events.click();await settle();
 assert.equal(env.root.dataset.voiceState,'speaking');assert.equal(env.call.hidden,false);assert.equal(env.clips[0],'/static/audio/azul-inicio-chamada.wav');
 assert.equal(env.requests.length,0);assert.ok(env.tracks.every(track=>track.readyState==='ended'));
 env.callAction.events.click();await settle();
 assert.equal(env.sources[0].stopped,true);assert.equal(env.root.dataset.voiceState,'listening');
 env.callEnd.events.click();assert.ok(env.tracks.every(track=>track.readyState==='ended'));
});

test('interrupting an in-flight transcription ignores its late result and releases the old capture',async()=>{
 let resolve;const env=setup({fetcher:()=>new Promise(done=>resolve=done)});
 await start(env);speak(env);await settle();env.callAction.events.click();await settle();
 assert.equal(env.requests[0].signal.aborted,true);assert.equal(env.tracks[0].readyState,'ended');
 resolve({ok:true,json:async()=>({text:'Late transcript'})});await settle();
 assert.equal(env.sent.some(event=>event.type==='azul:ask'),false);env.root.azulVoice.stop();
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
});

test('ending the call cancels transcription, restores text mode and ignores a late transcript',async()=>{
 let resolve;const env=setup({fetcher:()=>new Promise(done=>resolve=done)});
 await start(env);speak(env);await settle();env.callEnd.events.click();
 assert.equal(env.requests[0].signal.aborted,true);assert.equal(env.call.hidden,true);assert.equal(env.root.dataset.voiceCallOpen,'0');
 assert.equal(env.contexts[0].closed,true);assert.equal(env.root.azulVoice.isActive(),false);
 resolve({ok:true,json:async()=>({text:'Resposta atrasada'})});await settle();
 assert.equal(env.sent.some(event=>event.type==='azul:ask'),false);assert.equal(env.sent.at(-1).type,'azul:interrupt');
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
});

test('a microphone granted after cancellation is released immediately',async()=>{
 let resolve;const track={readyState:'live',stop(){this.readyState='ended';}};
 const env=setup({permission:()=>new Promise(done=>resolve=done)});await env.mic.events.click();await settle();
 env.root.azulVoice.stop();resolve({getTracks:()=>[track]});await settle();
 assert.equal(track.readyState,'ended');assert.equal(env.requests.length,0);
});

test('denied microphone permission leaves text available and no background request',async()=>{
 const env=setup({permission:async()=>{throw Object.assign(new Error('denied'),{name:'NotAllowedError'});}});
 await env.mic.events.click();await settle();assert.match(env.status.textContent,/Permita o microfone/);
 assert.equal(env.call.hidden,true);
 assert.equal(env.root.azulVoice.isActive(),false);assert.equal(env.requests.length,0);
});

test('server-provided voice limits bound the WAV and stop after the allowed turn',async()=>{
 const env=setup();env.root.azulAudioPolicy={current:{speech_seconds:3,silence_seconds:4,session_turns:1,session_minutes:1},check:async()=>true,record(){}};
 await start(env);assert.ok([...env.timers.values()].some(timer=>timer.ms===4000));
 for(let i=0;i<80;i++)env.feed(.1);await settle();
 assert.equal(env.requests.length,1);const bytes=Buffer.from(await env.requests[0].body.arrayBuffer());
 assert.equal(bytes.readUInt32LE(40),16000*3*2);
 env.root.dispatchEvent({type:'azul:reply',detail:{mode:'local',speechButton:{click(){}}}});
 env.root.dispatchEvent({type:'azul:voice-started'});env.root.dispatchEvent({type:'azul:voice-ended'});
 [...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
 assert.equal(env.root.azulVoice.isActive(),false);
});

test('a disabled conversation policy stops before requesting microphone permission',async()=>{
 const env=setup();env.root.azulAudioPolicy={current:{conversation_enabled:false},check:async()=>false};
 await env.mic.events.click();await settle();
 assert.equal(env.tracks.length,0);assert.equal(env.requests.length,0);assert.equal(env.call.hidden,true);
 assert.equal(env.contexts[0].closed,true);
});

test('voice-only denial ends dictation without closing the text session',async()=>{
 const env=setup({fetcher:async()=>({ok:false,status:403,json:async()=>({code:'audio_forbidden'})})});
 env.root.azulAudioPolicy={current:{},check:async()=>true,revoke:()=>env.root.azulVoice.stop()};
 env.input.value='Minha mensagem';
 env.dictate.events.click();await settle();speak(env);await settle();
 assert.equal(env.root.azulVoice.isActive(),false);
 assert.equal(env.input.value,'Minha mensagem');
 assert.equal(env.sent.some(event=>event.type==='azul:access-changed'),false);
});


test('IJA Fly opens voice without playing the Azul identity recording', async()=>{
 const env=setup({identity:{agentId:'ija-fly',agentName:'IJA Fly'}});
 await env.mic.events.click();await settle();await settle();
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.clips.length,0);
 assert.ok(env.mic['aria-label'].includes('IJA Fly'));
 env.root.azulVoice.stop();
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
});


test('selected profile uses its own greeting instead of the original Marin clip',async()=>{
 const clip='/static/audio/azul-falas/'+'a'.repeat(64)+'.wav';
 const env=setup({identity:{voiceProfile:'jett',callWelcome:clip}});
 await start(env);
 assert.equal(env.clips[0],clip);
 assert.ok(!env.clips.includes('/static/audio/azul-inicio-chamada.wav'));
 env.root.azulVoice.stop();
});


test('the approved Bossa opening never falls back to a device voice even with a stale engine flag',async()=>{
 let called=0;
 const clip='/static/audio/azul-falas/'+'b'.repeat(64)+'.wav?v=111111111111';
 const env=setup({identity:{voiceEngine:'browser-pt-BR',voiceProfile:'bossa',callWelcome:clip},nativeVoice:{speak(){called++;}}});
 await start(env);
 assert.equal(called,0);assert.equal(env.clips[0],clip);
 assert.equal(env.root.dataset.voiceState,'listening');env.root.azulVoice.stop();
});

function memoryStorage(){
 const values=new Map();
 return {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key),values};
}
function pilot(storage, {identity,policy,...options}={}){
 const env=setup({...options,storage,identity:{agentId:'azul',transcribeUrl:'/api/azul/transcrever',token:'',
  chatKey:'secret-chat-key',usageScope:'dev-scope',conversationId:'active-conversation',
  navigation:{textContent:JSON.stringify({dev:'/dev',board:'/quadro',agro:'/agro/admin',home:'/azul'})},...identity}});
 const current={conversation_enabled:true,session_minutes:1,session_turns:2,usage_scope:'dev-scope',...policy};
 env.root.azulAudioPolicy={current,check:async kind=>kind==='conversation'&&current.conversation_enabled,record(){}};
 env.root.azulScreen={enabled:()=>false,setEnabled:value=>{env.shared=value;}};
 return env;
}
async function leaveCall({sharing=false,muted=false}={}){
 const storage=memoryStorage(), from=pilot(storage);
 from.root.azulScreen.enabled=()=>sharing;
 await start(from);speak(from);await settle();
 assert.equal(from.root.azulVoice.prepareNavigation('/dev'),true);
 if(muted)from.muteButton.events.click({isTrusted:true});
 assert.equal(storage.values.size,0);
 from.windowEvents.pagehide();
 assert.equal(storage.values.size,1);
 assert.ok(from.tracks.every(track=>track.readyState==='ended'));
 assert.equal(from.root.azulVoice.isActive(),false);
 assert.equal(from.shared,false);
 return storage;
}

function toggleMute(env){return env.muteButton.events.click({isTrusted:true});}

test('the internal retry keeps listening and never reads a transcript as a command or reveals form content',async()=>{
 for (const actionPage of ['', 'dev']) {
  const env=pilot(memoryStorage(),{identity:{actionPage},
   fetcher:async()=>({ok:true,json:async()=>({text:'Ah, era aquela'})})});
  await start(env);speak(env);await settle();
  let played=false;
  const speechButton=actionPage?null:{click(){played=true;}};
  env.root.dispatchEvent({type:'azul:reply',detail:{mode:'voice_retry',speechButton}});
  if(speechButton) {
   assert.equal(played,true);
   env.root.dispatchEvent({type:'azul:voice-started'});
   env.root.dispatchEvent({type:'azul:voice-ended'});
   [...env.timers.values()].find(timer=>timer.ms===200).fn();
  }
  await settle();
  assert.equal(env.root.dataset.voiceState,'listening');
  assert.match(env.callDescription.textContent,/Pode repetir/);
  assert.equal(env.callDescription.textContent.includes('Ah, era aquela'),!actionPage);
  assert.equal(env.clips.length,1);
  env.root.azulVoice.stop();
 }
});

test('mute discards the partial turn, releases capture and keeps the current call and screen',async()=>{
 const env=pilot(memoryStorage());
 await start(env);
 assert.equal(env.muteControl.hidden,false);
 assert.equal(env.muteButton['aria-label'],'Silenciar microfone');
 for(let i=0;i<8;i++)env.feed();
 const oldInput=env.nodes.at(-1).onaudioprocess;
 toggleMute(env);
 assert.equal(env.root.dataset.voiceState,'muted');
 assert.equal(env.root.dataset.voiceMuted,'1');
 assert.equal(env.muteButton['aria-pressed'],'true');
 assert.equal(env.muteLabel.textContent,'Reativar');
 assert.equal(env.callTitle.textContent,'Microfone silenciado');
 assert.equal(env.callAction.hidden,true);
 assert.equal(env.root.azulVoice.isActive(),true);
 assert.equal(env.call.hidden,false);
 assert.equal(env.shared,undefined);
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
 assert.ok(![...env.timers.values()].some(timer=>[8000,30500].includes(timer.ms)));
 oldInput({inputBuffer:{getChannelData:()=>new Float32Array(2048)}});
 env.callAction.events.click();env.action.events.click();env.callResume.events.click();
 env.muteButton.events.click({isTrusted:false});
 await settle();
 assert.equal(env.requests.length,0);
 assert.equal(env.tracks.length,2);
 let checks=0;
 env.root.azulAudioPolicy.check=async kind=>{checks++;return kind==='conversation';};
 await toggleMute(env);
 assert.equal(checks,1);
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.muteButton['aria-pressed'],'false');
 assert.equal(env.callAction.hidden,false);
 assert.equal(env.tracks.filter(t=>t.readyState==='live').length,1);
 assert.equal(env.contexts.length,1);
 assert.equal(env.clips.length,1);
 assert.ok([...env.timers.values()].some(timer=>timer.ms===59600));
 env.callEnd.events.click();
 assert.equal(env.muteControl.hidden,true);
});

test('mute aborts pending transcription and a late result cannot send a command after unmuting',async()=>{
 let resolve;
 const env=actionPilot({fetcher:()=>new Promise(done=>{resolve=done;})});
 await start(env);speak(env);await settle();
 toggleMute(env);
 assert.equal(env.requests[0].signal.aborted,true);
 assert.equal(env.root.dataset.voiceState,'muted');
 await toggleMute(env);
 resolve({ok:true,json:async()=>({text:'Clique em salvar',action_page:'dev'})});await settle();
 assert.equal(env.sent.some(event=>event.type==='azul:ask'),false);
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.cancellations,0);
 env.callEnd.events.click();
});

test('mute never cuts off a greeting or an answer, and unmuting mid-answer waits for playback to end',async()=>{
 const env=pilot(memoryStorage());
 await env.mic.events.click();await settle();
 toggleMute(env);
 assert.equal(env.root.dataset.voiceState,'speaking');
 assert.equal(env.muteStatus.hidden,false);
 assert.equal(env.sources[0].stopped,undefined);
 env.sources[0].onended();[...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
 assert.equal(env.root.dataset.voiceState,'muted');
 assert.equal(env.tracks.length,1);
 await toggleMute(env);
 speak(env);await settle();
 toggleMute(env);
 let played=0;
 const question='Qual quadro você quer abrir?';
 env.root.dispatchEvent({type:'azul:reply',detail:{mode:'navigation',navigationQuestion:question,speechButton:{click(){played++;}}}});
 env.root.dispatchEvent({type:'azul:voice-started'});
 assert.equal(played,1);
 assert.equal(env.root.dataset.voiceState,'speaking');
 assert.equal(env.callDescription.textContent,question);
 await toggleMute(env);
 assert.equal(env.root.dataset.voiceState,'speaking');
 assert.equal(env.tracks.length,2);
 assert.equal(env.sent.filter(event=>event.type==='azul:interrupt').length,1);
 env.root.dispatchEvent({type:'azul:voice-ended'});
 [...env.timers.values()].filter(timer=>timer.ms===200).at(-1).fn();await settle();
 assert.equal(env.root.dataset.voiceState,'listening');
 toggleMute(env);
 assert.equal(env.callDescription.textContent,question);
 env.callEnd.events.click();
});

test('a muted call changes screens without requesting the microphone until a fresh gesture',async()=>{
 const storage=await leaveCall({sharing:true,muted:true});
 const env=pilot(storage,{page:'/dev',clock:1004000,permissionState:'prompt',policy:{session_minutes:4,session_turns:10}});
 await env.root.azulVoice.resumeNavigation();
 assert.equal(env.root.dataset.voiceState,'muted');
 assert.equal(env.root.dataset.voiceMuted,'1');
 assert.equal(env.muteButton.hidden,false);
 assert.equal(env.shared,true);
 assert.equal(env.tracks.length,0);
 assert.equal(env.contexts.length,0);
 await toggleMute(env);
 assert.equal(env.tracks.length,1);
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.ok([...env.timers.values()].some(timer=>timer.ms===56000));
 speak(env);await settle();
 assert.equal(env.root.azulVoice.prepareNavigation('/quadro'),false);
 env.callEnd.events.click();
});

test('a late grant after muting and a late policy response after muting again never start capture',async()=>{
 let grant,approve;
 const track={readyState:'live',stop(){this.readyState='ended';}};
 const env=pilot(memoryStorage(),{permission:()=>new Promise(done=>{grant=done;})});
 await env.mic.events.click();await settle();
 toggleMute(env);
 grant({getTracks:()=>[track]});await settle();
 assert.equal(track.readyState,'ended');
 assert.equal(env.nodes.length,0);
 env.root.azulAudioPolicy.check=()=>new Promise(done=>{approve=done;});
 const pending=toggleMute(env);await settle();
 toggleMute(env);
 approve(true);await pending;
 assert.equal(env.root.dataset.voiceState,'muted');
 assert.equal(env.clips.length,0);
 assert.equal(env.nodes.length,0);
 env.callEnd.events.click();
});

test('a muted call cannot resume after a changed session, revocation, backgrounding or a lower turn limit',async()=>{
 for(const reason of ['chatKey','usageScope','conversationId','policy','denied','hidden','turns','time']){
  const env=pilot(memoryStorage());
  await start(env);
  if(reason==='turns'){
   speak(env);await settle();
   toggleMute(env);
   env.root.dispatchEvent({type:'azul:reply',detail:{mode:'blocked'}});await settle();
   env.sources.at(-1).onended();[...env.timers.values()].filter(timer=>timer.ms===200).at(-1).fn();await settle();
   env.root.azulAudioPolicy.current.session_turns=1;
  }else toggleMute(env);
  assert.equal(env.root.dataset.voiceState,'muted',reason);
  if(reason==='time')[...env.timers.values()].find(timer=>timer.ms===60000).fn();
  else if(reason==='hidden'){env.document.hidden=true;env.documentEvents.visibilitychange();env.document.hidden=false;}
  else if(reason==='policy')env.root.azulAudioPolicy.current.usage_scope='other-login';
  else if(reason==='denied')env.root.azulAudioPolicy.check=async()=>false;
  else if(reason!=='turns')env.root.dataset[reason]='other';
  await toggleMute(env);
  assert.equal(env.tracks.length,2,reason);
  assert.equal(env.root.azulVoice.isActive(),false,reason);
 }
});

test('the mute control is exclusive to internal pilot conversations',async()=>{
 for(const reason of ['public','fly','nonpilot','frame','dictation']){
  const identity=({public:{transcribeUrl:'/portal-cidadao/transcrever',token:'public'},fly:{agentId:'ija-fly'},nonpilot:{navigation:null}})[reason];
  const env=pilot(memoryStorage(),{identity});
  if(reason==='frame')env.window.top={};
  if(reason==='dictation'){env.root.azulAudioPolicy.check=async()=>true;env.dictate.events.click();await settle();}
  else if(reason==='fly'){await env.mic.events.click();await settle();}
  else await start(env);
  assert.equal(env.muteControl.hidden,true,reason);
  toggleMute(env);
  assert.equal(env.root.dataset.voiceState,'listening',reason);
  env.root.azulVoice.stop();
 }
});

test('a voice navigation resumes once with current permissions, time, turns and screen sharing intact',async()=>{
 const storage=await leaveCall({sharing:true});
 const raw=[...storage.values.values()][0];
 assert.doesNotMatch(raw,/secret-chat-key|csrf|Qual seu nome|audio\/wav/);
 const env=pilot(storage,{page:'/dev',clock:1004000,policy:{session_minutes:4,session_turns:10}});
 await env.root.azulVoice.resumeNavigation();
 assert.equal(storage.values.size,0);
 assert.ok(env.sent.some(event=>event.type==='azul:open'));
 assert.equal(env.call.hidden,false);
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.shared,true);
 assert.equal(env.tracks.length,1);
 assert.equal(env.clips.length,0);
 assert.ok([...env.timers.values()].some(timer=>timer.ms===56000));
 speak(env); await settle();
 assert.equal(env.requests[0].headers['X-Azul-Conversation'],'active-conversation');
 assert.equal(env.root.azulVoice.prepareNavigation('/quadro'),false);
 env.root.dispatchEvent({type:'azul:reply',detail:{mode:'local',speechButton:{click(){}}}});
 env.root.dispatchEvent({type:'azul:voice-started'});
 env.root.dispatchEvent({type:'azul:voice-ended'});
 [...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
 assert.equal(env.root.azulVoice.isActive(),false);
 assert.equal(env.shared,false);
 await env.root.azulVoice.resumeNavigation();
 assert.equal(env.tracks.length,1);
});

test('a normal internal link or GET filter carries the call without storing query data',async()=>{
 for (const type of ['click','submit']) {
  const storage=memoryStorage(), from=pilot(storage);
  await start(from);
  const href='https://ija.test/dev?filtro=privado';
  const item={href,action:href,method:'get',target:'_self',hasAttribute:()=>false,closest:()=>item};
  from.documentEvents[type]({type,target:item,isTrusted:true});
  assert.equal(storage.values.size,0);
  from.windowEvents.pagehide();
  assert.doesNotMatch([...storage.values.values()][0],/privado/);
  const env=pilot(storage,{page:'/dev?filtro=privado',clock:1003000});
  await env.root.azulVoice.resumeNavigation();
  assert.equal(env.root.dataset.voiceState,'listening');
  assert.equal(env.shared,undefined);
  env.callEnd.events.click();
 }
});

test('cancelled navigation, explicit stop, background tabs and noncatalog actions leave no call to resume',async()=>{
 for(const reason of ['end','hidden','aborted','ctrl','download','post','blank','external','portal','agro','login','unknown','untrusted','dictation']){
  const storage=memoryStorage(), env=pilot(storage);
  if(reason==='dictation'){env.dictate.events.click();await settle();}
  else await start(env);
  const href=({external:'https://other.test/dev',portal:'/portal-cidadao/',agro:'/agro/admin',login:'/login',unknown:'/other'})[reason]||'/dev';
  const item={href,action:href,method:'post',target:reason==='blank'?'_blank':'',
    hasAttribute:key=>key==='download'&&reason==='download',closest:()=>item};
  const event={type:reason==='post'?'submit':'click',target:item,ctrlKey:reason==='ctrl',isTrusted:reason!=='untrusted'};
  env.documentEvents[event.type](event);
  if(reason==='aborted')event.defaultPrevented=true;
  if(reason==='end')env.callEnd.events.click();
  if(reason==='hidden'){env.document.hidden=true;env.documentEvents.visibilitychange();env.document.hidden=false;}
  env.windowEvents.pagehide();
  assert.equal(storage.values.size,0,reason);
 }
});

test('invalid or expired handoffs, changed accounts, disabled voice and history traversal never request capture',async()=>{
 const base=await leaveCall();
 for (const options of [{page:'/quadro'},{referrer:'https://other.test/azul'},{referrer:'https://ija.test/changed'},
  {navType:'reload'},{navType:'back_forward'},{clock:1030000},{policy:{session_turns:1}},
  {identity:{usageScope:'changed'}},{identity:{conversationId:'changed'}},{policy:{usage_scope:'changed'}},
  {policy:{conversation_enabled:false}},{identity:{agentId:'ija-fly'}},{identity:{transcribeUrl:'/portal-cidadao/transcrever'}},
  {permissionState:'denied'},{hidden:true}]){
  const storage=memoryStorage();for (const [key,value] of base.values)storage.setItem(key,value);
  const env=pilot(storage,{page:'/dev',clock:1003000,...options});env.document.hidden=!!options.hidden;
  await env.root.azulVoice.resumeNavigation();
  assert.equal(storage.values.size,0);
  assert.equal(env.tracks.length,0,JSON.stringify(options));
  assert.equal(env.root.azulVoice.isActive(),false);
 }
});

test('a suspended context gets a chance to run while capture is active and offers a single gesture on timeout',async()=>{
 const storage=await leaveCall();
 let attemptedWithMic=false;
 const env=pilot(storage,{page:'/dev',clock:1003000,resumeAudio:({tracks,contexts})=>{
  if(contexts.length===1){attemptedWithMic=tracks[0]?.readyState==='live';return new Promise(()=>{});}
 }});
 const result=env.root.azulVoice.resumeNavigation();
 await settle();
 assert.equal(attemptedWithMic,true);
 [...env.timers.values()].find(timer=>timer.ms===1500).fn();
 await result;
 assert.equal(env.tracks[0].readyState,'ended');
 assert.equal(env.nodes.length,0);
 assert.equal(env.callResume.hidden,false);
 assert.equal(env.callAction.hidden,true);
 assert.equal(env.callActionLabel.hidden,true);
 assert.equal(env.root.dataset.voiceState,'paused');
 await env.callResume.events.click();
 assert.equal(env.callResume.hidden,true);
 assert.equal(env.callAction.hidden,false);
 assert.equal(env.callActionLabel.hidden,false);
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.clips.length,0);
 env.callEnd.events.click();
});

test('only an already granted microphone resumes automatically and a late permission check respects cancellation',async()=>{
 const storage=await leaveCall();
 const env=pilot(storage,{page:'/dev',clock:1003000,permissionState:'prompt'});
 await env.root.azulVoice.resumeNavigation();
 assert.equal(env.callResume.hidden,false);
 assert.equal(env.tracks.length,0);
 env.callEnd.events.click();await env.callResume.events.click();
 assert.equal(env.tracks.length,0);
 const second=await leaveCall();
 const next=pilot(second,{page:'/dev',clock:1003000});
 let finish;
 next.root.azulAudioPolicy.check=()=>new Promise(resolve=>{finish=resolve;});
 const pending=next.root.azulVoice.resumeNavigation();
 next.root.azulVoice.stop();finish(true);await pending;
 assert.equal(next.tracks.length,0);
});

test('a frame cannot consume a handoff intended for the top-level page',async()=>{
 const storage=await leaveCall();
 const env=pilot(storage,{page:'/dev',clock:1003000});
 env.window.top={};
 await env.root.azulVoice.resumeNavigation();
 assert.equal(env.tracks.length,0);
 assert.equal(storage.values.size,1);
});

test('the voice handler runs after runtime setup and before the companion and screen pagehide handlers',()=>{
 for(const template of ['_chatbot_widget.html','azul_chat.html']){
  const html=fs.readFileSync('app/templates/'+template,'utf8');
  const voice=html.indexOf('js/azul-voice-chat.js');
  assert.ok(html.indexOf('js/azul-runtime.js')>=0 && voice>html.indexOf('js/azul-runtime.js'));
  assert.ok(voice<html.indexOf('js/azul-companion.js'));
  assert.ok(voice<html.indexOf('js/azul-screen.js'));
 }
});

function actionPilot({identity, ...options}={}) {
 const env = pilot(memoryStorage(), {
  page:'/dev?private=filter',
  fetcher:async()=>({ok:true,json:async()=>({text:'Preencha o campo com valor reservado',action_page:'dev'})}),
  ...options, identity:{page:'/dev',actionPage:'dev',...identity}
 });
 env.cancellations=0;
 env.root.azulCommands={cancel(){env.cancellations++;}};
 return env;
}

test('only the live authorized transcript event can claim a voice action, exactly once',async()=>{
 const env=actionPilot({identity:{actionExample:'Diga “clique na aba Erros”.'}});
 const claims=[];
 env.root.addEventListener('azul:ask',event=>{
  const {ownsTurn}=env.root.azulVoice;
  claims.push(ownsTurn({...event}),ownsTurn(event),ownsTurn(event));
 });
 await start(env);
 assert.match(env.callDescription.textContent,/abrir uma tela/);
 assert.match(env.callDescription.textContent,/leia a tela/);
 assert.match(env.callDescription.textContent,/clique na aba Erros/);
 assert.doesNotMatch(env.callDescription.textContent,/Filtrar/);
 speak(env);await settle();
 const request=env.requests[0];
 assert.equal(request.url,'/api/azul/transcrever');
 assert.equal(request.headers['X-Azul-Action-Page'],'/dev');
 assert.doesNotMatch(JSON.stringify(request.headers),/private|reservado/);
 assert.equal(env.root.dataset.voiceState,'waiting');
 assert.doesNotMatch(env.callDescription.textContent+env.status.textContent,/reservado/);
 assert.deepEqual(claims,[false,true,false]);
 const ask=env.sent.find(event=>event.type==='azul:ask');
 assert.equal(env.root.azulVoice.ownsTurn(ask),false);
 env.callEnd.events.click();
 assert.equal(env.cancellations,1);
});

test('an unclaimed voice event expires at the end of dispatch, even while waiting',async()=>{
 const env=actionPilot();
 await start(env);speak(env);await settle();
 const event=env.sent.find(event=>event.type==='azul:ask');
 assert.ok(event);
 assert.equal(env.root.dataset.voiceState,'waiting');
 assert.equal(env.root.azulVoice.ownsTurn(event),false);
 env.root.azulVoice.stop();
});

test('action turns fail closed when server approval is missing, changed, or lost before dispatch',async()=>{
 for(const reason of ['missing','different','path','params','id','key','scope','conversation','policy','hidden','frame','removed']){
  let resolve;
  const env=actionPilot({fetcher:()=>new Promise(done=>{resolve=done;})});
  await start(env);speak(env);await settle();
  assert.equal(env.requests[0].headers['X-Azul-Action-Page'],'/dev');
  if(reason==='path')env.window.location.pathname='/quadro';
  if(reason==='params')env.window.location.search='?changed';
  if(reason==='id')env.root.dataset.actionPage='board';
  if(reason==='key')env.root.dataset.chatKey='other';
  if(reason==='scope')env.root.dataset.usageScope='other';
  if(reason==='conversation')env.root.dataset.conversationId='other';
  if(reason==='policy')env.root.azulAudioPolicy.current.conversation_enabled=false;
  if(reason==='hidden')env.document.hidden=true;
  if(reason==='frame')env.window.top={};
  if(reason==='removed')delete env.root.azulCommands;
  const page=reason==='missing'?undefined:reason==='different'?'board':'dev';
  resolve({ok:true,json:async()=>({text:'Valor privado',action_page:page})});await settle();
  assert.equal(env.sent.some(event=>event.type==='azul:ask'),false,reason);
  assert.equal(env.root.azulVoice.isActive(),false,reason);
  assert.doesNotMatch(env.status.textContent,/Valor privado/);
  assert.match(env.status.textContent,/confirmar seu acesso/);
 }
 const stale=actionPilot();
 await start(stale);stale.root.dataset.chatKey='new-login';speak(stale);await settle();
 assert.equal(stale.requests.length,0);
 assert.equal(stale.root.azulVoice.isActive(),false);
});

test('dictation, public, Fly, framed and noncatalog pages never obtain or claim an action turn',async()=>{
 for(const reason of ['dictation','public','fly','frame','unknown','wrong-page','missing-id','missing-commands']){
  const identity=({
   public:{transcribeUrl:'/portal-cidadao/transcrever',token:'public'},
   fly:{agentId:'ija-fly'},
   unknown:{page:'/unknown'},
   'wrong-page':{page:'/quadro'},
   'missing-id':{actionPage:''}
  })[reason];
  const env=actionPilot({identity,...(reason==='unknown'?{page:'/unknown'}:{})});
  if(reason==='frame')env.window.top={};
  if(reason==='missing-commands')delete env.root.azulCommands;
  let claimed=false;
  env.root.addEventListener('azul:ask',event=>{claimed=env.root.azulVoice.ownsTurn(event);});
  if(reason==='dictation'){
   env.root.azulAudioPolicy.check=async()=>true;
   env.dictate.events.click();await settle();
  }else if(reason==='fly'){await env.mic.events.click();await settle();}
  else await start(env);
  speak(env);await settle();
  assert.equal(env.requests[0].headers['X-Azul-Action-Page'],undefined,reason);
  assert.equal(claimed,false,reason);
  if(reason==='dictation')assert.match(env.input.value,/Preencha/);
  env.root.azulVoice.stop();
 }
});

test('local voice action feedback stays visible while listening again and respects the original turn limit',async()=>{
 const env=actionPilot();
 await start(env);speak(env);await settle();
 const reply={type:'azul:reply',detail:{mode:'action',actionMessage:'Campo preenchido. Revise antes de salvar.'}};
 env.root.dispatchEvent(reply);
 env.root.dispatchEvent(reply);
 await settle();
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.callDescription.textContent,reply.detail.actionMessage);
 assert.equal(env.tracks.filter(track=>track.readyState==='live').length,1);
 assert.equal(env.cancellations,0);
 speak(env);await settle();
 assert.notEqual(env.callDescription.textContent,reply.detail.actionMessage);
 env.root.dispatchEvent(reply);await settle();
 assert.equal(env.root.azulVoice.isActive(),false);
 assert.equal(env.cancellations,1);
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
});

test('spoken action prompts survive playback and are canceled on interruption or stop',async()=>{
 const env=actionPilot();
 await start(env);speak(env);await settle();
 let played=0;
 const question='Quer substituir o conteúdo do campo?';
 env.root.dispatchEvent({type:'azul:reply',detail:{mode:'action',actionMessage:question,speechButton:{click(){played++;}}}});
 env.root.dispatchEvent({type:'azul:voice-started'});
 assert.equal(played,1);
 assert.equal(env.callDescription.textContent,question);
 env.root.dispatchEvent({type:'azul:voice-ended'});
 [...env.timers.values()].find(timer=>timer.ms===200).fn();await settle();
 assert.equal(env.root.dataset.voiceState,'listening');
 assert.equal(env.callDescription.textContent,question);
 assert.equal(env.cancellations,0);
 speak(env);await settle();
 env.callAction.events.click();await settle();
 assert.equal(env.cancellations,2); // Interrupt, then stop at the turn limit.
 assert.notEqual(env.callDescription.textContent,question);
});

// 2048 samples at 48 kHz per callback. Keep the test clock in whole milliseconds.
function feedBlocks(env,count,level){
 for(let i=0;i<count;i++)env.feed(level,43);
}

test('pilot sends both words after a natural pause or a softer final word, even if a callback stalls',async()=>{
 for(const [pause,word,level] of [[29,15,.035],[12,25,.014]]){
  const env=pilot(memoryStorage());await start(env);
  feedBlocks(env,10,.03);
  env.feed(0,1800); // One delayed callback represents only 43 ms of audio.
  feedBlocks(env,pause-1,0);
  feedBlocks(env,word,level);
  assert.equal(env.requests.length,0);
  feedBlocks(env,36,0);await settle();
  assert.equal(env.requests.length,1);
  const wav=Buffer.from(await env.requests[0].body.arrayBuffer());
  const lastWordSample=Math.floor((10+pause+word-1)*2048*16000/48000);
  assert.equal(wav.readInt16LE(44+lastWordSample*2),Math.round(level*32767));
  assert.ok(env.tracks.every(track=>track.readyState==='ended'));
  env.root.azulVoice.stop();
 }
});

test('soft background noise cannot trigger transcription or keep a pilot turn open',async()=>{
 const silence=pilot(memoryStorage());await start(silence);
 feedBlocks(silence,180,.014);
 [...silence.timers.values()].find(timer=>timer.ms===8000).fn();
 assert.equal(silence.requests.length,0);
 assert.equal(silence.root.azulVoice.isActive(),false);
 const env=pilot(memoryStorage());await start(env);
 feedBlocks(env,5,.03);feedBlocks(env,60,.014);await settle();
 assert.equal(env.requests.length,1);
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
 env.root.azulVoice.stop();
});

test('pilot keeps the configured duration cap during continuous loud input',async()=>{
 const env=pilot(memoryStorage(),{policy:{speech_seconds:3}});await start(env);
 feedBlocks(env,80,.1);await settle();
 assert.equal(env.requests.length,1);
 const wav=Buffer.from(await env.requests[0].body.arrayBuffer());
 assert.equal(wav.readUInt32LE(40),16000*3*2);
 assert.ok(env.tracks.every(track=>track.readyState==='ended'));
 env.root.azulVoice.stop();
});

test('internal dictation retains its earlier end-of-speech timing',async()=>{
 const env=pilot(memoryStorage());env.root.azulAudioPolicy.check=async()=>true;
 env.dictate.events.click();await settle();
 feedBlocks(env,10,.03);feedBlocks(env,28,0);await settle();
 assert.equal(env.requests.length,1);
 assert.equal(env.requests[0].headers['X-Azul-Navigation'],undefined);
 assert.equal(env.input.value,'Qual seu nome?');
 assert.equal(env.sent.some(event=>event.type==='azul:ask'),false);
});
