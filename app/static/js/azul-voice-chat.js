/* Microphone turns use the same guarded chat as text. No direct voice-agent session. */
(() => {
  const navigationKey = 'azul-voice-navigation';
  const grace = 20000;
  function takeNavigation() {
    try {
      const raw = sessionStorage.getItem(navigationKey);
      sessionStorage.removeItem(navigationKey);
      if (raw && raw.length <= 1500) return JSON.parse(raw);
    } catch (_) { /* Storage is optional. A normal call still works. */ }
    return null;
  }
  function catalogPaths(catalog) {
    try {
      const paths = JSON.parse(catalog.textContent);
      if (paths && typeof paths === 'object' && !Array.isArray(paths)) {
        return new Set(Object.values(paths).filter(path => typeof path === 'string' &&
          /^\/[a-zA-Z0-9_/-]+$/.test(path) && !path.includes('//') &&
          !/^\/(?:api|auth|login|logout|portal-cidadao|agro)(?:\/|$)/.test(path)));
      }
    } catch (_) { /* Missing catalog disables continuity. */ }
    return new Set();
  }
  for (const root of new Set([...document.querySelectorAll('[data-azul-help]'), ...document.querySelectorAll('[data-azul-companion]')])) {
    const agentName = root.dataset.agentName || 'Azul';
    const agentText = text => root.dataset.agentId === 'ija-fly' ? text.replace(/da (?:AZUL|Azul)/g, 'do IJA Fly').replace(/(?:a |A )?(?:AZUL|Azul)/g, 'IJA Fly') : text;
    const controls = root.querySelector('[data-voice-controls]');
    if (!controls || root.azulVoice) continue;
    const mic = controls.querySelector('[data-microphone]'), action = controls.querySelector('[data-voice-action]');
    const dictate = controls.querySelector('[data-dictate]');
    const status = controls.querySelector('[data-microphone-status]') || root.querySelector('[data-microphone-status]');
    const call = root.querySelector('[data-voice-call]');
    const callTitle = call?.querySelector('[data-call-title]'), callDescription = call?.querySelector('[data-call-description]');
    const callAction = call?.querySelector('[data-call-action]'), callActionLabel = call?.querySelector('[data-call-action-label]');
    const callEnd = call?.querySelector('[data-call-end]');
    const callResume = call?.querySelector('[data-call-resume]');
    const muteControl = call?.querySelector('[data-call-mute-control]'), muteButton = call?.querySelector('[data-call-mute]');
    const muteLabel = call?.querySelector('[data-call-mute-label]'), muteStatus = call?.querySelector('[data-call-mute-status]');
    const url = root.dataset.transcribeUrl;
    if (!['/api/azul/transcrever','/portal-cidadao/transcrever'].includes(url)) { controls.hidden = true; continue; }
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!navigator.mediaDevices?.getUserMedia || !Context) {
      mic.disabled = true; if (dictate) dictate.disabled = true;
      root.dataset.voiceNotice = '1'; status.textContent = 'O microfone precisa de um navegador compatível e de HTTPS ou localhost.'; continue;
    }
    let active = false, version = 0, context = null, capture = null, request = null, clipSource = null, greeted = false;
    let phase = 'idle', mode = 'conversation', turns = 0, sessionTimer = null, nextTimer = null, moduleReady = null;
    let navigationQuestion = '', phaseText = '', muted = false, session = null;
    const sessionChanged = 'Recarregue a página para atualizar sua sessão.';
    const catalog = root.querySelector('[data-azul-navigation]');
    const canNavigate = url === '/api/azul/transcrever' && root.dataset.agentId === 'azul' && !!catalog;
    const paths = canNavigate ? catalogPaths(catalog) : new Set();
    let departure = null, started = 0, deadline = 0, turnLimit = 0;
    let commandTurn = null;
    function actionScope() {
      const {agentId, actionPage, page, chatKey, usageScope, conversationId} = root.dataset;
      if (!active || mode !== 'conversation' || !canNavigate || agentId !== 'azul' || !actionPage ||
          !root.azulCommands || !internalCall() || !paths.has(page) || window.location.pathname !== page ||
          root.azulAudioPolicy.current.usage_scope !== usageScope || Date.now() >= deadline) return null;
      return {actionPage, page, chatKey, usageScope, conversationId, commands:root.azulCommands, href:window.location.href};
    }
    function sameActionScope(scope) {
      const current = actionScope();
      return current && Object.keys(scope).every(key => scope[key] === current[key]);
    }
    // Only the event dispatched synchronously for the authorized audio can be claimed.
    function ownsTurn(event) {
      const turn = commandTurn;
      if (!turn || turn.event !== event) return false;
      commandTurn = null;
      return turn.version === version && phase === 'waiting' && event.detail.voice === true &&
        event.detail.message === turn.message && !event.detail.intent && !!sameActionScope(turn.scope);
    }
    function cancelCommands() {
      commandTurn = null;
      root.azulCommands?.cancel?.();
    }
    function state(value, text, notice = false) {
      phaseText = text;
      if (muted && value === 'speaking' && !clipSource) text = 'Ouça a resposta da AZUL.';
      if (muted && value === 'preparing') text = 'Preparando o áudio da resposta…';
      phase = value; root.dataset.voiceState = value; root.dataset.voiceMode = active ? mode : '';
      root.dataset.voiceNotice = notice ? '1' : '0';
      mic.setAttribute('aria-pressed', String(active && mode === 'conversation'));
      mic.setAttribute('aria-label', active ? agentText('Encerrar conversa por voz com a AZUL') : agentText('Conversar por voz com a AZUL'));
      mic.setAttribute('title', active ? 'Encerrar conversa por voz' : agentText('Conversar por voz com a AZUL. Sua fala será transcrita por IA.'));
      mic.querySelector('span').textContent = active ? 'Encerrar voz' : 'Conversar por voz';
      if (dictate) {
        dictate.setAttribute('aria-pressed',String(active && mode === 'dictation'));
        dictate.setAttribute('aria-label',active && mode === 'dictation' ? 'Concluir ditado' : 'Ditar mensagem');
      }
      action.hidden = !active || mode === 'dictation' || muted;
      const actionText = value === 'listening' ? 'Enviar fala' : 'Interromper e falar';
      const actionLabel = action.querySelector?.('[data-voice-action-label]');
      if (actionLabel) actionLabel.textContent = actionText; else action.textContent = actionText;
      action.setAttribute('aria-label',actionText); action.setAttribute('title',actionText);
      status.textContent = controls.hidden ? '' : text;
      const calling = active && mode === 'conversation';
      root.dataset.voiceCallOpen = calling ? '1' : '0';
      if (call) {
        const wasOpen = !call.hidden;
        call.hidden = !calling;
        callTitle.textContent = ({starting:'Conectando…',paused:'Conversa pausada',muted:'Microfone silenciado',listening:'Estou ouvindo',transcribing:'Entendendo sua fala…',waiting:'Pensando na sua pergunta…',preparing:'Preparando a voz…',speaking:agentText('A AZUL está falando')})[value] || agentText('Conversa com a AZUL');
        callDescription.textContent = navigationQuestion && ['preparing','speaking','listening','muted'].includes(value)
          ? navigationQuestion : text;
        const label = value === 'listening' ? 'Enviar fala' : 'Falar agora';
        callActionLabel.textContent = label; callAction.setAttribute('aria-label',label); callAction.setAttribute('title',label);
        callAction.disabled = value === 'starting' || value === 'paused' || muted;
        callAction.hidden = value === 'paused' || muted;
        callActionLabel.hidden = callAction.hidden;
        if (callResume) callResume.hidden = value !== 'paused';
        if (muteButton) {
          root.dataset.voiceMuted = muted ? '1' : '0';
          const hidden = !calling || !session || value === 'paused';
          const verb = muted ? 'Reativar' : 'Silenciar';
          if (muteControl) muteControl.hidden = hidden;
          muteButton.hidden = hidden;
          muteButton.setAttribute('aria-pressed',String(muted));
          muteButton.setAttribute('aria-label',verb + ' microfone');
          muteButton.setAttribute('title',verb + ' microfone');
          if (muteLabel) { muteLabel.textContent = verb; muteLabel.hidden = hidden; }
          if (muteStatus) muteStatus.hidden = !muted || value === 'muted';
        }
        if (calling && !wasOpen) call.focus();
        else if (!calling && wasOpen) mic.focus();
      }
    }
    function release(segment) {
      if (!segment) return;
      clearTimeout(segment.silenceTimer); clearTimeout(segment.limitTimer);
      segment.node?.disconnect(); segment.source?.disconnect(); segment.gain?.disconnect();
      if (segment.node?.port) segment.node.port.onmessage = null;
      if (segment.node) segment.node.onaudioprocess = null;
      segment.stream.getTracks().forEach(track => track.stop());
    }
    function stopClip() {
      root.azulNativeVoice?.stop();
      if (!clipSource) return;
      clipSource.onended = null;
      try { clipSource.stop(); } catch (_) {}
      clipSource.disconnect(); clipSource = null;
      root.azulCompanion?.speaking(false);
    }
    async function sayClip(kind) {
      // Do not play the Azul-branded recording in the Agro identity.
      if (root.dataset.agentId === 'ija-fly') { listen(); return; }
      const expected = version, controller = new AbortController(); request = controller;
      const clips = {
        welcome:{url:'/static/audio/azul-inicio-chamada.wav',text:agentText('Olá! Sou a AZUL. Como posso ajudar você?')},
        scope:{url:'/static/audio/azul-escopo-chamada.wav',text:'Posso ajudar com o sistema, saúde, dengue e dados epidemiológicos. Sobre qual desses assuntos você quer conversar?'}
      };
      if (root.dataset.voiceProfile && root.dataset.voiceProfile !== 'original') {
        const url = kind === 'welcome' ? root.dataset.callWelcome : root.dataset.callScope;
        if (!/^\/static\/audio\/azul-falas\/[a-f0-9]{64}\.wav(?:\?v=[a-f0-9]{12})?$/.test(url || '')) { request = null; listen(); return; }
        clips[kind].url = url;
      }
      state('preparing',agentText('A AZUL está entrando na conversa…')); root.azulCompanion?.thinking(true);
      const timeout = setTimeout(() => controller.abort(),10000);
      try {
        const response = await fetch(clips[kind].url,{signal:controller.signal,credentials:'same-origin'});
        if (!response.ok) throw new Error('Clip unavailable');
        const bytes = await response.arrayBuffer();
        if (expected !== version || !active) return;
        const decoded = await context.decodeAudioData(bytes);
        if (expected !== version || !active) return;
        request = null;
        const source = context.createBufferSource(); clipSource = source; source.buffer = decoded; source.connect(context.destination);
        source.onended = () => {
          if (clipSource !== source) return;
          source.disconnect(); clipSource = null; root.azulCompanion?.speaking(false);
          if (active && expected === version) nextTimer = setTimeout(listen,200);
        };
        root.azulCompanion?.thinking(false); root.azulCompanion?.speaking(true);
        state('speaking',clips[kind].text); source.start(); root.azulAudioPolicy?.record(clips[kind].url);
      } catch (_) {
        if (expected === version && active) { request = null; root.azulCompanion?.thinking(false); listen(); }
      } finally { clearTimeout(timeout); }
    }
    function stop(message = 'Microfone desligado. Você pode continuar escrevendo.') {
      const wasCalling = active && mode === 'conversation';
      active = false; version++; navigationQuestion = ''; muted = false; session = null;
      cancelCommands();
      departure = null;
      clearTimeout(sessionTimer); clearTimeout(nextTimer);
      request?.abort(); request = null;
      stopClip();
      release(capture); capture = null;
      root.azulCompanion?.listening(false); root.azulCompanion?.thinking(false); root.azulCompanion?.stopVoice();
      root.azulCompanion?.useAudioContext(null);
      context?.close().catch(() => {}); context = null; moduleReady = null;
      if (wasCalling) root.azulScreen?.setEnabled(false);
      state('idle',message,message !== 'Microfone desligado. Você pode continuar escrevendo.');
    }
    function wav(segment) {
      const samples = new Float32Array(segment.count);
      let offset = 0;
      for (const block of segment.blocks) { samples.set(block,offset); offset += block.length; }
      const count = Math.min(16000*(root.azulAudioPolicy?.current.speech_seconds || 30), Math.floor(samples.length * 16000 / segment.rate));
      const bytes = new ArrayBuffer(44 + count * 2), view = new DataView(bytes);
      const word = (at,text) => { for (let i=0;i<text.length;i++) view.setUint8(at+i,text.charCodeAt(i)); };
      word(0,'RIFF'); view.setUint32(4,36+count*2,true); word(8,'WAVE'); word(12,'fmt ');
      view.setUint32(16,16,true); view.setUint16(20,1,true); view.setUint16(22,1,true);
      view.setUint32(24,16000,true); view.setUint32(28,32000,true); view.setUint16(32,2,true); view.setUint16(34,16,true);
      word(36,'data'); view.setUint32(40,count*2,true);
      for (let i=0;i<count;i++) {
        const from = Math.floor(i * segment.rate / 16000), to = Math.min(samples.length,Math.floor((i+1) * segment.rate / 16000));
        let sum = 0; for (let j=from;j<to;j++) sum += samples[j];
        const value = Math.max(-1,Math.min(1,sum / Math.max(1,to-from)));
        view.setInt16(44+i*2,Math.round(value * (value < 0 ? 32768 : 32767)),true);
      }
      return new Blob([bytes],{type:'audio/wav'});
    }
    async function finishTurn() {
      const segment = capture, expected = version;
      if (!segment || !active) return;
      capture = null; release(segment); root.azulCompanion?.listening(false);
      if (segment.heard < .2) { stop('Não ouvi uma fala. Toque no microfone para tentar novamente.'); return; }
      const scope = segment.actionScope;
      const refusal = 'Não consegui confirmar seu acesso a esta tela. Atualize a página para continuar.';
      if (scope && !sameActionScope(scope)) { stop(refusal); return; }
      state('transcribing','Entendendo sua fala…'); root.azulCompanion?.thinking(true);
      const controller = new AbortController(); request = controller;
      const timeout = setTimeout(() => controller.abort(),35000);
      try {
        const response = await fetch(url,{
          method:'POST',signal:controller.signal,credentials:'same-origin',
          headers:{'Content-Type':'audio/wav','X-CSRFToken':root.dataset.csrf,
            'X-Azul-Voice-Mode':mode,
            'X-Azul-Conversation':root.dataset.conversationId || '',
            ...(canNavigate && mode === 'conversation' ? {'X-Azul-Navigation':'1'} : {}),
            ...(scope ? {'X-Azul-Action-Page':scope.page} : {}),
            ...(root.dataset.token ? {'X-Portal-Chat-Token':root.dataset.token} : {'X-Azul-Chat-Key':root.dataset.chatKey})},
          body:wav(segment)
        });
        if (expected !== version || !active) return;
        const result = await response.json();
        if (expected !== version || !active) return;
        if (!response.ok || !result.text) {
          if (result.code === 'audio_forbidden') { root.azulAudioPolicy.revoke(); return; }
          if ([401,403,409].includes(response.status)) root.dispatchEvent(new CustomEvent('azul:access-changed'));
          throw new Error(result.error || 'Não consegui entender essa fala. Tente novamente.');
        }
        request = null;
        if (scope && (result.action_page !== scope.actionPage || !sameActionScope(scope))) {
          stop(refusal); return;
        }
        if (mode === 'dictation') {
          const input = root.querySelector('[data-compose-input]');
          const text = input.value ? input.value.trimEnd() + ' ' + result.text : result.text;
          if (text.length > (input.maxLength > 0 ? input.maxLength : 1500)) {
            stop('O ditado excedeu o espaço da mensagem. Envie o texto atual antes de ditar mais.'); return;
          }
          stop(); input.value = text; input.dispatchEvent(new Event('input',{bubbles:true})); input.focus(); return;
        }
        turns++; navigationQuestion = '';
        state('waiting',canNavigate && !scope ? result.text : agentText('A AZUL está preparando sua resposta…'));
        const event = new CustomEvent('azul:ask',{detail:{message:result.text,voice:true}});
        if (scope) commandTurn = {event, scope, version:expected, message:result.text};
        try { root.dispatchEvent(event); }
        finally { commandTurn = null; }
      } catch (error) {
        if (expected === version) stop(error.name === 'AbortError' ? 'A fala demorou. Tente novamente ou escreva sua pergunta.' : error.message);
      } finally { clearTimeout(timeout); }
    }
    function setSessionLimits(previous) {
      const limits = root.azulAudioPolicy?.current || {};
      started = previous?.started ?? Date.now();
      deadline = Math.min(previous?.deadline ?? Infinity, started + (limits.session_minutes || 5)*60000);
      turnLimit = Math.min(previous?.turnLimit ?? Infinity, limits.session_turns || 10);
      clearTimeout(sessionTimer);
      sessionTimer = setTimeout(() => stop('A conversa por voz foi encerrada. Toque no microfone para retomar.'), deadline - Date.now());
    }
    function beginSession(previous) {
      if (muteButton && mode === 'conversation' && internalCall()) {
        const {chatKey, usageScope, conversationId} = root.dataset;
        session = {chatKey, usageScope, conversationId};
      }
      setSessionLimits(previous);
    }
    function sameSession() {
      return !session || (internalCall() && root.dataset.agentId === 'azul' &&
        root.azulAudioPolicy.current.usage_scope === session.usageScope &&
        Object.keys(session).every(key => session[key] === root.dataset[key]));
    }
    async function activateAudio(audio) {
      if (audio.state === 'running') return true;
      let timer;
      try {
        // A suspended context may leave resume() pending until a user gesture.
        return await Promise.race([
          audio.resume().then(() => !audio.state || audio.state === 'running'),
          new Promise(done => { timer = setTimeout(() => done(false), 1500); })
        ]);
      } catch (_) { return false; }
      finally { clearTimeout(timer); }
    }
    function pauseForGesture() {
      release(capture); capture = null;
      root.azulCompanion?.useAudioContext(null);
      context?.close().catch(() => {}); context = null;
      if (!callResume) { stop('Toque no microfone para continuar a conversa.'); return; }
      state('paused', 'O microfone está desligado. Toque em Retomar para continuar.');
    }
    function waitForUnmute() {
      state('muted','Toque em Reativar para voltar a falar.');
    }
    async function listen(resuming = false) {
      const expected = version;
      // The pilot can mute while the next turn is still waiting for authorization.
      if (session && !muted) state('starting','Ligando o microfone…');
      if (!muted && !resuming && active && mode==='conversation' && greeted && root.azulAudioPolicy && !await root.azulAudioPolicy.check('conversation')) {
        if (active && expected===version) stop(root.azulAudioPolicy.message); return;
      }
      if (expected!==version) return;
      if (!sameSession()) { stop(sessionChanged); return; }
      if (session && (greeted || resuming)) setSessionLimits({started, deadline, turnLimit});
      const limits=root.azulAudioPolicy?.current || {};
      if (!active || document.hidden || Date.now() >= deadline || turns >= Math.min(turnLimit, limits.session_turns || 10)) {
        if (active) stop('Conversa concluída. Toque no microfone para começar outra.');
        return;
      }
      if (muted) { waitForUnmute(); return; }
      if (!session) state('starting','Ligando o microfone…');
      try {
        const stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
        if (!active || expected !== version || document.hidden) { stream.getTracks().forEach(track => track.stop()); return; }
        if (!sameSession()) {
          stream.getTracks().forEach(track => track.stop());
          stop(sessionChanged); return;
        }
        if (mode === 'conversation' && !greeted) {
          greeted = true; stream.getTracks().forEach(track => track.stop());
          sayClip('welcome'); return;
        }
        const segment = {stream,blocks:[],count:0,heard:0,lastSpeech:0,actionScope:actionScope()};
        capture = segment;
        if (resuming && !context) {
          // Active capture can unlock Web Audio. No PCM is collected until it runs.
          context = new Context(); root.azulCompanion?.useAudioContext(context);
          const ready = await activateAudio(context);
          if (expected !== version || capture !== segment) return;
          if (!ready) { pauseForGesture(); return; }
        }
        segment.rate = context.sampleRate;
        segment.silenceTimer = setTimeout(() => { if (capture === segment && segment.heard < .2) stop('Não ouvi uma fala. Toque no microfone para tentar novamente.'); },(limits.silence_seconds || 8)*1000);
        segment.limitTimer = setTimeout(() => { if (capture === segment) finishTurn(); },(limits.speech_seconds || 30)*1000+500);
        segment.source = context.createMediaStreamSource(stream); segment.gain = context.createGain(); segment.gain.gain.value = 0;
        const allowPauses = canNavigate && mode === 'conversation';
        let sinceSpeech = 0, quiet = 0;
        const receive = ({samples,rms}) => {
          if (capture !== segment || !active) return;
          const seconds = samples.length / segment.rate;
          segment.blocks.push(samples); segment.count += samples.length;
          const speech = rms > .018;
          if (speech) segment.heard += seconds;
          let ended;
          if (allowPauses) {
            // Count captured audio so a delayed callback cannot cut off the next word.
            // A softer ending can extend a pause, but cannot start or sustain a turn alone.
            sinceSpeech = speech ? 0 : sinceSpeech + seconds;
            quiet = rms > .010 ? 0 : quiet + seconds;
            ended = sinceSpeech >= 2.5 || (sinceSpeech >= 1.5 && quiet >= .6);
          } else {
            if (speech) segment.lastSpeech = performance.now();
            ended = performance.now()-segment.lastSpeech > 1100;
          }
          if ((segment.heard >= .2 && ended) || segment.count / segment.rate >= (limits.speech_seconds || 30)) finishTurn();
        };
        if (context.audioWorklet && typeof AudioWorkletNode === 'function') {
          try {
            moduleReady ||= context.audioWorklet.addModule('/static/js/azul-mic-processor.js?v=20261110-1');
            await moduleReady;
            if (capture !== segment || !active || expected !== version) return;
            segment.node = new AudioWorkletNode(context,'azul-mic');
            segment.node.port.onmessage = event => receive(event.data);
          } catch (_) { /* Older or restricted browsers can still capture bounded PCM. */ }
        }
        if (capture !== segment || !active || expected !== version) return;
        if (!segment.node) {
          segment.node = context.createScriptProcessor(2048,1,1);
          segment.node.onaudioprocess = event => {
            const samples = new Float32Array(event.inputBuffer.getChannelData(0));
            receive({samples,rms:Math.sqrt(samples.reduce((sum,value)=>sum+value*value,0)/samples.length)});
          };
        }
        segment.source.connect(segment.node); segment.node.connect(segment.gain); segment.gain.connect(context.destination);
        root.azulCompanion?.thinking(false); root.azulCompanion?.listening(true);
        let hint = 'A AZUL está ouvindo. Fale sobre o sistema ou saúde.';
        if (canNavigate) {
          hint = 'Você pode pedir para abrir uma tela. A conversa continua nas telas compatíveis.';
          if (root.azulScreen) hint = root.azulScreen.enabled()
            ? 'Pergunte sobre os dados visíveis ou diga “Pare de ler a tela”.'
            : 'Peça para abrir uma tela ou diga “Azul, leia a tela”.';
          if (segment.actionScope) hint += ' ' + (root.dataset.actionExample || 'Experimente “clique em Filtrar”.');
        }
        state('listening',root.dataset.agentId === 'ija-fly' ? 'O IJA Fly está ouvindo. Fale sobre sua operação no Agro.' : hint);
      } catch (error) {
        if (expected !== version) return;
        stop(error.name === 'NotAllowedError' ? agentText('Permita o microfone no navegador para conversar com a AZUL.') : 'Não foi possível abrir o microfone. Confira seu aparelho ou continue pelo texto.');
      }
    }
    async function start(selectedMode = 'conversation') {
      if (active) { stop(); root.dispatchEvent(new CustomEvent('azul:interrupt')); return; }
      if (controls.hidden || (selectedMode === 'conversation' && mic.hidden)) return;
      mode = selectedMode;
      root.azulCompanion?.stopVoice(); root.azulCompanion?.closeGuide();
      active = true; const expected = ++version; turns = 0; greeted = false;
      root.dispatchEvent(new CustomEvent('azul:interrupt'));
      state('starting',agentText('Permita o microfone para conversar com a AZUL.'));
      try {
        context = new Context(); root.azulCompanion?.useAudioContext(context);
        if (!await activateAudio(context)) throw new Error('Audio unavailable');
      } catch (_) { if (expected === version) stop('Não foi possível ativar o áudio. Tente novamente.'); return; }
      if (!active || expected !== version) return;
      if (root.azulAudioPolicy && !await root.azulAudioPolicy.check(mode==='dictation'?'microphone':'conversation')) {
        if (active && expected === version) stop(root.azulAudioPolicy.message);
        return;
      }
      if (!active || expected !== version) return;
      beginSession();
      listen();
    }
    mic.addEventListener('click',() => start('conversation'));
    dictate?.addEventListener('click',() => {
      if (active && mode === 'dictation') { if (phase === 'listening') finishTurn(); else stop(); return; }
      start('dictation');
    });
    function speakNext() {
      if (muted || phase === 'starting' || phase === 'paused') return;
      if (phase === 'listening') { finishTurn(); return; }
      if (!active) return;
      cancelCommands(); navigationQuestion = '';
      clearTimeout(nextTimer); version++; request?.abort(); request = null; release(capture); capture = null; stopClip(); root.azulCompanion?.stopVoice();
      root.dispatchEvent(new CustomEvent('azul:interrupt')); listen();
    }
    action.addEventListener('click',speakNext);
    callAction?.addEventListener('click',speakNext);
    callEnd?.addEventListener('click',() => { stop(); root.dispatchEvent(new CustomEvent('azul:interrupt')); });
    root.addEventListener('azul:reply',event => {
      if (!active || phase !== 'waiting') return;
      const {speechButton,mode} = event.detail || {};
      if (canNavigate && mode === 'voice_retry') {
        // Never display a potential form value as a failed command.
        const heard = !root.dataset.actionPage && /^[\p{L}\p{M} !?,.…-]{1,64}$/u.test(phaseText)
          ? 'Ouvi “' + phaseText + '”. ' : '';
        navigationQuestion = heard + 'Pode repetir o pedido com outras palavras?';
        if (!speechButton) { listen(); return; }
      }
      if (canNavigate && mode === 'navigation') navigationQuestion = event.detail.navigationQuestion || '';
      if (canNavigate && mode === 'action' && root.dataset.actionPage && root.azulCommands) {
        navigationQuestion = event.detail.actionMessage || '';
        if (!speechButton) {
          state('starting',navigationQuestion);
          listen();
          return;
        }
      }
      if (['blocked','clarify'].includes(mode)) { sayClip('scope'); return; }
      if (!speechButton) { stop('A resposta está no chat. O áudio está indisponível agora.'); return; }
      state('preparing','Preparando o áudio da resposta. Você pode interromper para falar.');
      speechButton.click();
    });
    root.addEventListener('azul:voice-started',() => {
      if (active && phase === 'preparing') state('speaking','Ouça a resposta ou toque em Falar agora para interromper.');
    });
    root.addEventListener('azul:voice-ended',() => {
      if (!active || phase !== 'speaking') return;
      nextTimer = setTimeout(listen,200);
    });
    root.addEventListener('azul:voice-error',() => { if (active) stop('O áudio não pôde ser reproduzido. A resposta continua no chat.'); });
    root.addEventListener('azul:reply-error',() => { if (active) stop('A conversa foi interrompida. Continue pelo texto ou tente novamente.'); });
    root.addEventListener('azul:access-changed',() => { stop(sessionChanged); mic.disabled = true; if (dictate) dictate.disabled = true; });
    function internalCall() {
      return paths.size && call && window.top === window && !root.dataset.token && root.dataset.chatKey &&
        root.dataset.usageScope && root.dataset.conversationId && !document.hidden &&
        !controls.hidden && !mic.disabled && root.azulAudioPolicy?.current.conversation_enabled === true;
    }
    function prepareNavigation(path, event) {
      departure = null;
      if (!internalCall() || !sameSession() || !active || !greeted || mode !== 'conversation' || phase === 'paused' ||
          turns >= turnLimit || Date.now() >= deadline || !paths.has(path)) return false;
      departure = {path, event, expires:Date.now() + grace};
      return true;
    }
    function followLink(event) {
      departure = null;
      if (!active || !event.isTrusted || event.defaultPrevented || event.ctrlKey || event.metaKey ||
          event.altKey || event.shiftKey || event.button > 0) return;
      const submit = event.type === 'submit';
      const item = submit ? event.target : event.target.closest?.('a[href]');
      if (!item || item.hasAttribute('download')) return;
      const button = event.submitter;
      const target = button?.getAttribute('formtarget') ?? item.target;
      if (target && target.toLowerCase() !== '_self') return;
      if (submit && (button?.getAttribute('formmethod') || item.method).toLowerCase() !== 'get') return;
      try {
        const href = submit ? (button?.hasAttribute('formaction') ? button.formAction : item.action) : item.href;
        const next = new URL(href, window.location.href);
        if (next.origin !== window.location.origin || next.username || next.password ||
            next.searchParams.get('area') === 'agro' || (!submit && next.hash &&
              next.pathname === window.location.pathname && next.search === window.location.search)) return;
        prepareNavigation(next.pathname, event);
      } catch (_) { /* Ignore malformed links. */ }
    }
    if (paths.size) {
      document.addEventListener('click', followLink, true);
      document.addEventListener('submit', followLink, true);
    }
    // Load this listener before companion and screen cleanup. A cancelled navigation never writes to storage.
    window.addEventListener('pagehide', () => {
      try {
        const now = Date.now();
        if (departure && !departure.event?.defaultPrevented && departure.expires > now && internalCall() && sameSession() &&
            active && phase !== 'paused' && turns < turnLimit && now < deadline) {
          sessionStorage.setItem(navigationKey, JSON.stringify({
            origin:window.location.origin, from:window.location.pathname, to:departure.path, saved:now,
            scope:root.dataset.usageScope, conversation:root.dataset.conversationId,
            started, deadline, turns, turnLimit, muted, sharing:root.azulScreen?.enabled() === true
          }));
        }
      } catch (_) { /* If storage is unavailable, the call ends here. */ }
      stop();
    }, true);
    function arrived(marker) {
      if (!marker || active || !internalCall() || marker.scope !== root.dataset.usageScope ||
          (marker.muted !== undefined && typeof marker.muted !== 'boolean') || (marker.muted && !muteButton) ||
          marker.conversation !== root.dataset.conversationId || marker.origin !== window.location.origin ||
          marker.to !== window.location.pathname || !paths.has(marker.to)) return false;
      const entry = performance.getEntriesByType?.('navigation')[0];
      if (entry?.type !== 'navigate' || entry.redirectCount || !document.referrer) return false;
      const source = new URL(document.referrer);
      const now = Date.now();
      return source.origin === marker.origin && source.pathname === marker.from &&
        [marker.started, marker.deadline, marker.saved, marker.turns, marker.turnLimit].every(Number.isSafeInteger) &&
        marker.started <= marker.saved && marker.saved <= now && now - marker.saved < grace &&
        marker.deadline > now && marker.deadline - marker.started <= 600000 &&
        marker.turns >= 0 && marker.turns < marker.turnLimit && marker.turnLimit <= 20;
    }
    async function checkContinuation() {
      const policy = root.azulAudioPolicy;
      try {
        return await policy.check('conversation') && internalCall() &&
          policy.current.usage_scope === root.dataset.usageScope;
      } catch (_) { return false; }
    }
    async function resumeNavigation() {
      if (window.top !== window) return;
      const marker = takeNavigation();
      if (!arrived(marker)) return;
      const expected = ++version;
      if (!await checkContinuation() || expected !== version || !arrived(marker)) return;
      mode = 'conversation'; turns = marker.turns; greeted = true;
      beginSession(marker);
      if (turns >= turnLimit || Date.now() >= deadline) { stop(); return; }
      active = true;
      root.dispatchEvent(new CustomEvent('azul:open'));
      muted = marker.muted === true;
      if (muted) waitForUnmute();
      else state('starting', 'Retomando a conversa nesta tela…');
      if (marker.sharing === true) root.azulScreen?.setEnabled(true);
      if (muted) return;
      let permission;
      try { permission = (await navigator.permissions.query({name:'microphone'})).state; }
      catch (_) { /* Some browsers require a new gesture to request the microphone. */ }
      if (expected !== version || !active) return;
      if (permission === 'denied') { stop('Permita o microfone no navegador para continuar.'); return; }
      if (permission !== 'granted') { pauseForGesture(); return; }
      await listen(true);
    }
    async function resumeMicrophone() {
      const expected = ++version;
      state('starting', 'Retomando a conversa…');
      try {
        if (!context) { context = new Context(); root.azulCompanion?.useAudioContext(context); }
        if (!await activateAudio(context) || expected !== version || !await checkContinuation()) {
          if (expected === version) stop('Não foi possível retomar a conversa. Toque no microfone para começar outra.');
          return;
        }
        if (active && expected === version) await listen(true);
      } catch (_) {
        if (expected === version) stop('Não foi possível retomar a conversa.');
      }
    }
    callResume?.addEventListener('click', () => {
      if (active && phase === 'paused' && internalCall()) return resumeMicrophone();
    });
    muteButton?.addEventListener('click', event => {
      if (!active || !session || phase === 'paused' || (muted && !event?.isTrusted)) return;
      if (!sameSession()) { stop(sessionChanged); return; }
      muted = !muted;
      // Playback and already submitted turns continue. Only discard unsent input.
      if (muted && ['starting','listening','transcribing'].includes(phase)) {
        clearTimeout(nextTimer); version++;
        request?.abort(); request = null;
        release(capture); capture = null;
        root.azulCompanion?.listening(false); root.azulCompanion?.thinking(false);
        waitForUnmute();
      } else if (phase === 'muted') {
        return resumeMicrophone();
      } else {
        state(phase,phaseText);
      }
    });
    document.addEventListener('visibilitychange',() => { if (document.hidden) stop(); });
    root.azulVoice = {stop,isActive:()=>active,ownsTurn,prepareNavigation,resumeNavigation};
    state('idle',agentText('Fale com a AZUL. O áudio será enviado para transcrição por IA. Evite dados pessoais.'));
  }
})();
