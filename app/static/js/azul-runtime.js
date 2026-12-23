/* Server-owned audio controls and anonymous per-conversation metering labels. */
(() => {
  const roots=new Set([...document.querySelectorAll('[data-azul-help]'),...document.querySelectorAll('[data-azul-companion]')]);
  for(const root of roots){
    const publicChat=root.hasAttribute('data-portal-chat');
    const pilotScope=!publicChat && root.dataset.agentId==='azul' &&
      root.querySelector('[data-azul-navigation]') && root.dataset.usageScope;
    let accessChanged=false;
    let policy={}, revision=0;
    try{policy=JSON.parse(root.querySelector('[data-audio-policy]')?.textContent||'{}')||{};}catch(_){}
    const storageKey='azul_meter_'+(root.dataset.usageScope||'anonymous');
    const uuid=()=>crypto.randomUUID().replaceAll('-','');
    try{root.dataset.conversationId=sessionStorage.getItem(storageKey)||uuid();sessionStorage.setItem(storageKey,root.dataset.conversationId);}catch(_){root.dataset.conversationId=uuid();}
    function newConversation(){root.dataset.conversationId=uuid();try{sessionStorage.setItem(storageKey,root.dataset.conversationId);}catch(_){}}
    root.addEventListener('click',event=>{const button=event.target.closest('[data-clear],[data-new]');if(button&&!button.disabled)newConversation();});
    function headers(){return{'X-CSRFToken':root.dataset.csrf||'','X-Azul-Conversation':root.dataset.conversationId,
      ...(publicChat?{'X-Portal-Chat-Token':root.dataset.token}:{'X-Azul-Chat-Key':root.dataset.chatKey})};}
    function apply(value){
      const sound=value.sound_enabled===true, microphone=value.microphone_enabled===true;
      const conversation=sound && microphone && value.conversation_enabled===true;
      const soundChanged=(policy.sound_enabled===true)!==sound;
      // Ignore outstanding policy responses after any permission is withdrawn.
      if((policy.sound_enabled&&!sound)||(policy.microphone_enabled&&!microphone)||
          (policy.conversation_enabled&&!conversation))revision++;
      if(sound && (policy.voice_style!==value.voice_style||policy.voice_profile!==value.voice_profile)){
        root.azulVoice?.stop(conversation?'A voz foi atualizada. Toque no microfone para retomar.':undefined);
        root.azulCompanion?.clearAudio?.();
      }
      policy={...value,sound_enabled:sound,microphone_enabled:microphone,conversation_enabled:conversation};
      if (value.voice_profile) {
        root.dataset.voiceProfile=value.voice_profile;
        root.dataset.voiceEngine=value.voice_engine || 'server';
        root.dataset.voiceStyle=value.voice_style || '';
      }
      root.dataset.callWelcome=conversation ? value.call_welcome || '' : '';
      root.dataset.callScope=conversation ? value.call_scope || '' : '';
      root.dataset.soundEnabled=sound?'1':'0';
      root.dataset.microphoneEnabled=microphone?'1':'0';
      root.dataset.conversationEnabled=conversation?'1':'0';
      const input=root.querySelector('[data-compose-input]');if(input&&value.max_message_chars)input.maxLength=value.max_message_chars;
      const controls=root.querySelector('[data-voice-controls]');if(controls)controls.hidden=!microphone;
      const mode=root.dataset.voiceMode;
      if((mode==='conversation'&&!conversation)||(mode==='dictation'&&!microphone))root.azulVoice?.stop();
      if(soundChanged){
        if(!sound)root.azulCompanion?.clearAudio();
        root.dispatchEvent(new CustomEvent('azul:sound-changed'));
      }
    }
    function revoke(){
      apply({...policy,sound_enabled:false,microphone_enabled:false,conversation_enabled:false,call_welcome:'',call_scope:''});
    }
    async function refresh(){
      if(accessChanged)return false;
      const expected=revision;
      const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),5000);
      try{
        const response=await fetch('/api/azul/politica'+(publicChat?'?audience=public':''),{credentials:'same-origin',cache:'no-store',signal:controller.signal});
        if(!response.ok)throw new Error();
        const value=await response.json();
        if(expected!==revision || accessChanged)return false;
        // A new login can have identical audio flags. Never capture in a stale tab.
        if(pilotScope && value.usage_scope!==pilotScope){
          root.dispatchEvent(new CustomEvent('azul:access-changed'));
          return false;
        }
        apply(value);return true;
      }
      catch(_){if(expected===revision)apply({unavailable:true});return false;}
      finally{clearTimeout(timer);}
    }
    root.azulAudioPolicy={
      get current(){return policy;},headers,
      get message(){return policy.unavailable?'Não foi possível confirmar a disponibilidade do áudio. Continue pelo texto.':'O som ou o microfone da AZUL está desativado nas configurações.';},
      async check(kind){if(!await refresh())return false;return policy[kind+'_enabled']===true;},
      record(clip){fetch('/api/azul/audio-evento',{method:'POST',credentials:'same-origin',keepalive:true,
        headers:{...headers(),'Content-Type':'application/json'},body:JSON.stringify({clip,event_id:uuid()})}).catch(()=>{});},
      refresh,revoke
    };
    apply(policy);
    root.addEventListener('azul:access-changed',()=>{accessChanged=true;revoke();});
    const interval=setInterval(()=>{
      if(!document.hidden && (root.querySelector('.azul-panel,.portal-chat-panel')?.hidden!==true ||
          document.querySelector('.azul-training-dialog[open],.screen-guide-panel,#devBriefing:not([hidden])')))refresh();
    },10000);
    window.addEventListener('pagehide',()=>clearInterval(interval));
    window.addEventListener('azul:policy-refresh',refresh);
  }
})();
