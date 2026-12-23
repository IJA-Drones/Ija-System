const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/js/azul-runtime.js','utf8');

test('a voice change stops the old call, releases old audio and applies the Bossa library',async()=>{
 const policy={voice_profile:'jett',voice_style:'jett-v2',sound_enabled:true,microphone_enabled:true,conversation_enabled:true};
 let next={...policy},cleared=0,stopped=0;
 const root={dataset:{},hasAttribute:()=>false,addEventListener(){},
  querySelector:key=>key==='[data-audio-policy]'?{textContent:JSON.stringify(policy)}:null,
  azulCompanion:{clearAudio(){cleared++;}},azulVoice:{stop(){stopped++;}}};
 vm.runInNewContext(source,{
  document:{querySelectorAll:()=>[root]},window:{addEventListener(){}},
  sessionStorage:{getItem:()=>null,setItem(){}},crypto:{randomUUID:()=> 'a'.repeat(32)},
  AbortController,setTimeout,clearTimeout,setInterval:()=>1,clearInterval(){},
  fetch:async()=>({ok:true,json:async()=>next})
 });
 await root.azulAudioPolicy.refresh();
 assert.equal(cleared,0);assert.equal(stopped,0);
 next={...policy,voice_profile:'bossa',voice_style:'azul-ptbr-bossa-v1',call_welcome:'/static/audio/azul-falas/new.wav'};
 await root.azulAudioPolicy.refresh();
 assert.equal(cleared,1);assert.equal(stopped,1);
 assert.equal(root.dataset.voiceProfile,'bossa');assert.equal(root.dataset.voiceEngine,'server');
 assert.equal(root.dataset.callWelcome,next.call_welcome);
 await root.azulAudioPolicy.refresh();
 assert.equal(cleared,1);assert.equal(stopped,1);
});

test('public audio revocation clears playback and microphone even with a late positive policy response',async()=>{
 const initial={sound_enabled:true,microphone_enabled:true,conversation_enabled:true,call_welcome:'welcome.wav'};
 const controls={hidden:true},input={value:'Rascunho'},events=[];
 let release,cleared=0,stopped=0;
 const root={dataset:{voiceMode:'conversation'},hasAttribute:()=>true,addEventListener(){},
  dispatchEvent:event=>events.push(event.type),
  querySelector:key=>({'[data-audio-policy]':{textContent:JSON.stringify(initial)},
    '[data-voice-controls]':controls,'[data-compose-input]':input}[key]),
  azulCompanion:{clearAudio(){cleared++;}},azulVoice:{stop(){stopped++;}}};
 vm.runInNewContext(source,{
  document:{querySelectorAll:()=>[root]},window:{addEventListener(){}},
  sessionStorage:{getItem:()=>null,setItem(){}},crypto:{randomUUID:()=> 'a'.repeat(32)},
  AbortController,setTimeout,clearTimeout,setInterval:()=>1,clearInterval(){},
  CustomEvent:class{constructor(type){this.type=type;}},
  fetch:url=>{
    assert.equal(url,'/api/azul/politica?audience=public');
    return new Promise(resolve=>{release=()=>resolve({ok:true,json:async()=>initial});});
  }
 });
 assert.equal(controls.hidden,false);
 const pending=root.azulAudioPolicy.check('sound');
 root.azulAudioPolicy.revoke();
 release();
 assert.equal(await pending,false);
 assert.equal(stopped,1);assert.equal(cleared,1);
 assert.equal(root.dataset.soundEnabled,'0');assert.equal(root.dataset.conversationEnabled,'0');
 assert.equal(root.dataset.callWelcome,'');
 assert.equal(controls.hidden,true);assert.equal(input.value,'Rascunho');
 assert.deepEqual(events,['azul:sound-changed']);
});

test('the DEV pilot revokes the old tab before capture even if another account also has audio enabled',async()=>{
 const flags={sound_enabled:true,microphone_enabled:true,conversation_enabled:true};
 const listeners={}, events=[];
 let scope='first-session',checks=0;
 const root={dataset:{usageScope:scope,agentId:'azul'},hasAttribute:()=>false,
  addEventListener(name,cb){listeners[name]=cb;},
  dispatchEvent(event){events.push(event.type);listeners[event.type]?.(event);},
  querySelector:key=>({'[data-audio-policy]':{textContent:JSON.stringify(flags)},'[data-azul-navigation]':{}}[key])};
 vm.runInNewContext(source,{
  document:{querySelectorAll:()=>[root]},window:{addEventListener(){}},
  sessionStorage:{getItem:()=>null,setItem(){}},crypto:{randomUUID:()=> 'a'.repeat(32)},
  AbortController,setTimeout,clearTimeout,setInterval:()=>1,clearInterval(){},
  CustomEvent:class{constructor(type){this.type=type;}},
  fetch:async()=>{checks++;return {ok:true,json:async()=>({...flags,usage_scope:scope})};}
 });
 assert.equal(await root.azulAudioPolicy.check('conversation'),true);
 scope='second-session';
 assert.equal(await root.azulAudioPolicy.check('conversation'),false);
 assert.ok(events.includes('azul:access-changed'));
 assert.equal(root.dataset.microphoneEnabled,'0');
 assert.equal(await root.azulAudioPolicy.check('microphone'),false);
 assert.equal(checks,2);
});
