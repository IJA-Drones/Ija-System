/* Azul's mascot, practical guide and explicit, cancellable voice playback. */
(() => {
  new Set([...document.querySelectorAll('[data-azul-help]'), ...document.querySelectorAll('[data-azul-companion]')]).forEach(root => {
    const agentName = root.dataset.agentName || 'Azul';
    const agentText = text => root.dataset.agentId === 'ija-fly' ? text.replace(/da (?:AZUL|Azul)/g, 'do IJA Fly').replace(/(?:a |A )?(?:AZUL|Azul)/g, 'IJA Fly') : text;
    if (root.azulCompanion) return;
    const voiceUrl = root.dataset.portalChat !== undefined ? '/portal-cidadao/voz' : '/api/azul/voz';
    const guide = root.querySelector('[data-guide]');
    const voiceStatus = root.querySelector('[data-voice-status]');
    let steps = [];
    try { steps = JSON.parse(root.querySelector('[data-guide-config]')?.textContent || '[]'); } catch (_) { /* Text chat still works. */ }
    if (!Array.isArray(steps)) steps = [];
    let stepIndex = 0, guideOpener = null, highlighted = null;
    let audio = null, audioRequest = null, voiceButton = null, voiceVersion = 0, statusListener = null;
    let thinking = false, listening = false, voicePlaying = false, reactionTimer = null, speechContext = null, playbackContext = null;
    const clips = new Map();
    // A narração do guia e do resumo também pode ficar fora do painel do chat.
    const speechButtons = new WeakSet();
    root.addEventListener('azul:sound-changed', () => {
      for (const button of document.querySelectorAll('.azul-speak')) {
        if (speechButtons.has(button)) button.style.display = root.dataset.soundEnabled === '1' ? '' : 'none';
      }
    });
    function setVoiceStatus(text) {
      if (voiceStatus) voiceStatus.textContent = text;
      statusListener?.(text);
    }
    function droneState(value) { root.dataset.droneState = value; }
    function settleDrone() { droneState(voicePlaying ? 'speak' : (thinking || audioRequest) ? 'think' : listening ? 'listen' : 'idle'); }
    function stopVoice() {
      root.azulNativeVoice?.stop();
      voiceVersion++;
      audioRequest?.abort();
      audioRequest = null;
      if (audio) { audio.pause?.(); try { audio.stop?.(); } catch (_) {} audio.src = ''; audio = null; }
      if (playbackContext) { playbackContext.close().catch(() => {}); playbackContext = null; }
      voicePlaying = false;
      if (voiceButton) {
        voiceButton.textContent = voiceButton.dataset.idleLabel || 'Ouvir resposta';
        voiceButton.setAttribute('aria-pressed', 'false');
        voiceButton.setAttribute('aria-busy', 'false');
      }
      voiceButton = null;
      setVoiceStatus('');
      statusListener = null;
      settleDrone();
    }
    function clearAudio() {
      stopVoice();
      for (const clip of clips.values()) URL.revokeObjectURL(clip.url);
      clips.clear();
    }
    async function loadClip(token, recording, controller, previous) {
      const key = recording || token + '|' + (root.dataset.voiceProfile || 'original') + '|' + (root.dataset.voiceStyle || '');
      const cached = clips.get(key);
      if (cached) {
        clips.delete(key);
        clips.set(key, cached);
        return cached;
      }
      const signal = controller.signal;
      const timer = setTimeout(() => controller.abort(), recording ? 10000 : 185000);
      try {
        const response = await fetch(recording || voiceUrl, recording ? {
          signal, credentials: 'same-origin'
        } : {
          method: 'POST', signal,
          headers: {'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf,
            'X-Azul-Conversation': root.dataset.conversationId || '',
            ...(root.dataset.token ? {'X-Portal-Chat-Token': root.dataset.token} : {})},
          body: JSON.stringify({token})
        });
        if (signal.aborted) return;
        if (!response.ok) {
          const failure = await response.json().catch(() => ({}));
          if (signal.aborted) return;
          if (failure.code === 'audio_forbidden') {
            root.azulAudioPolicy.revoke();
            return;
          }
          if ([401, 403].includes(response.status) || failure.code === 'access_changed') {
            root.dispatchEvent(new CustomEvent('azul:access-changed'));
            return;
          }
          // A busy worker has not started or charged this part. Retry once after the prior part.
          if (failure.code === 'voice_busy' && previous) {
            const prior = await previous;
            if (prior && !prior.error && !signal.aborted) return loadClip(token, recording, controller);
          }
          throw new Error(failure.error || 'A voz está indisponível agora. Continue pela resposta em texto.');
        }
        if (!/^audio\/(?:wav|x-wav|wave)(?:;|$)/i.test(response.headers.get('Content-Type') || '')) throw new Error('Não foi possível abrir o áudio. Atualize a página e tente novamente.');
        const blob = await response.blob();
        if (signal.aborted) return;
        if (!blob.size || blob.size > 9 * 1024 * 1024) throw new Error('Este áudio não está disponível. Continue pela resposta em texto.');
        const clip = {url: URL.createObjectURL(blob), blob};
        clips.set(key, clip);
        while (clips.size > 3) {
          const oldest = clips.keys().next().value;
          URL.revokeObjectURL(clips.get(oldest).url);
          clips.delete(oldest);
        }
        return clip;
      } finally { clearTimeout(timer); }
    }
    function attachSpeech(container, offer, idleLabel = 'Ouvir resposta', onStatus = null) {
      if (root.dataset.soundEnabled !== '1' || offer?.engine === 'browser-pt-BR') return;
      if (!offer || offer.url !== voiceUrl || typeof offer.token !== 'string' || typeof Audio !== 'function') return;
      const recorded = typeof offer.clip === 'string' && /^\/static\/audio\/azul-falas\/[a-f0-9]{64}\.wav(?:\?v=[a-f0-9]{12})?$/.test(offer.clip) ? offer.clip : null;
      const button = document.createElement('button');
      speechButtons.add(button);
      button.type = 'button';
      button.className = 'azul-speak';
      button.textContent = idleLabel;
      button.dataset.idleLabel = idleLabel;
      button.setAttribute('aria-label', idleLabel + ' com voz gerada por inteligência artificial');
      button.setAttribute('aria-pressed', 'false');
      button.addEventListener('click', async event => {
        if (root.dataset.soundEnabled !== '1') return;
        if (event?.isTrusted && root.azulVoice?.isActive()) {
          const wasPlaying = voiceButton === button;
          root.azulVoice.stop();
          if (wasPlaying) return;
        }
        if (voiceButton === button) { stopVoice(); return; }
        const wasConversation = root.azulVoice?.isActive();
        stopVoice();
        const version = voiceVersion;
        const controller = new AbortController();
        audioRequest = controller;
        voiceButton = button;
        statusListener = onStatus;
        button.setAttribute('aria-pressed', 'true');
        button.setAttribute('aria-busy', 'true');
        button.textContent = 'Parar preparação';
        settleDrone();

        const parts = !recorded && root.dataset.portalChat === undefined && Array.isArray(offer.parts)
          && [2, 3].includes(offer.parts.length) && offer.parts.every(part => typeof part === 'string' && part.length)
          ? offer.parts : [offer.token];
        // Unlock Web Audio on the original gesture, including "Ler resumo" followed by "Ouvir".
        const Context = window.AudioContext || window.webkitAudioContext;
        if (parts.length > 1 && Context && (!speechContext || speechContext.state === 'closed')) {
          try {
            playbackContext = new Context();
            playbackContext.resume().catch(() => {});
          } catch (_) { playbackContext = null; }
        }
        const context = playbackContext || speechContext;
        const current = () => version === voiceVersion && !controller.signal.aborted;
        function fail(error) {
          if (version !== voiceVersion) return;
          const message = error.name === 'AbortError' ? 'A preparação do áudio demorou. Tente novamente.' :
            error.name === 'NotAllowedError' ? 'Áudio pronto. Clique em ouvir novamente para reproduzir.' : error.message;
          stopVoice();
          setVoiceStatus(message);
          onStatus?.(message);
          root.dispatchEvent(new CustomEvent('azul:voice-error'));
        }
        if (root.azulAudioPolicy && !await root.azulAudioPolicy.check('sound')) {
          if (current()) stopVoice();
          return;
        }
        if (!current()) return;
        if (wasConversation && !root.azulVoice?.isActive()) { stopVoice(); return; }
        const sameProfile = !offer.profile || !root.dataset.voiceProfile || offer.profile === root.dataset.voiceProfile;
        const sameStyle = !root.dataset.voiceStyle || offer.style === root.dataset.voiceStyle || (!offer.style && root.dataset.voiceProfile === 'original');
        const selectedClip = sameProfile && sameStyle ? recorded : null;
        setVoiceStatus(selectedClip ? agentText('Carregando a voz da Azul…') : agentText('Preparando a voz da Azul…'));

        // Keep at most two requests in flight. A later clip must never play ahead of an earlier one.
        const pending = [];
        let failedAhead = false;
        function prepare(index) {
          if (index >= parts.length || !current() || failedAhead) return;
          const duplicate = parts.indexOf(parts[index]);
          if (duplicate < index) { pending[index] = pending[duplicate]; return; }
          pending[index] = loadClip(parts[index], selectedClip, controller, pending[index - 1]).catch(error => {
            // Revocations stop immediately in loadClip. Other failures wait for their turn.
            if (controller.signal.aborted) { fail(error); return; }
            failedAhead = true;
            return {error};
          });
        }
        async function play(index) {
          const clip = await pending[index];
          if (!current() || !clip) return;
          if (clip.error) throw clip.error;
          const playing = () => {
            if (!current()) return;
            audio.onplaying = null;
            voicePlaying = true;
            button.textContent = 'Parar áudio';
            button.setAttribute('aria-busy', 'false');
            setVoiceStatus(agentText('A Azul está falando · voz gerada por IA'));
            settleDrone();
            if (index === 0) {
              root.dispatchEvent(new CustomEvent('azul:voice-started'));
              if (selectedClip) root.azulAudioPolicy?.record(selectedClip);
              prepare(2);
            }
          };
          const decoded = context?.state === 'running' && await context.decodeAudioData(await clip.blob.arrayBuffer());
          if (!current()) return;
          if (decoded && context.state === 'running') {
            audio = context.createBufferSource();
            audio.buffer = decoded;
            audio.connect(context.destination);
          } else {
            audio = new Audio(clip.url);
            audio.onplaying = playing;
          }
          audio.onended = () => {
            if (!current()) return;
            if (index + 1 < parts.length) {
              voicePlaying = false;
              button.textContent = 'Parar preparação';
              button.setAttribute('aria-busy', 'true');
              setVoiceStatus('Preparando o próximo trecho…');
              settleDrone();
              play(index + 1).catch(fail);
              return;
            }
            stopVoice();
            root.dispatchEvent(new CustomEvent('azul:voice-ended'));
          };
          audio.onerror = () => fail(new Error('Não foi possível reproduzir o áudio. Tente ouvir novamente.'));
          if (audio.start) { audio.start(); playing(); } else await audio.play();
        }
        prepare(0);
        prepare(1);
        await play(0).catch(fail);
      });
      container.append(button);
      return button;
    }
    function removeHighlight() {
      highlighted?.classList.remove('azul-guide-highlight');
      highlighted = null;
    }
    function highlight(target) {
      removeHighlight();
      if (target === 'screen-list' || target === 'screen-form') {
        const selector = target === 'screen-list' ? '.app-content table' : '.app-content form';
        highlighted = [...document.querySelectorAll(selector)].find(el => !el.closest('[data-azul-help]') && el.getClientRects().length);
      } else if (typeof target === 'string') {
        try { highlighted = [...root.querySelectorAll(target)].find(el => el.getClientRects().length); } catch (_) { /* Unknown guide anchor. */ }
      }
      highlighted?.classList.add('azul-guide-highlight');
    }
    function renderGuide() {
      if (!guide || !steps.length) return;
      const step = steps[stepIndex];
      root.querySelector('[data-guide-progress]').textContent = `${stepIndex + 1} de ${steps.length}`;
      root.querySelector('[data-guide-title]').textContent = step.title;
      root.querySelector('[data-guide-body]').textContent = step.body;
      root.querySelector('[data-guide-prev]').disabled = stepIndex === 0;
      root.querySelector('[data-guide-next]').textContent = stepIndex === steps.length - 1 ? 'Concluir' : 'Próximo →';
      const links = root.querySelector('[data-guide-links]');
      links.replaceChildren();
      for (const item of step.links || []) {
        if (typeof item.url !== 'string' || !item.url.startsWith('/') || item.url.startsWith('//') || item.url.includes('\\')) continue;
        const url = new URL(item.url, window.location.origin);
        if (url.origin !== window.location.origin) continue;
        const link = document.createElement('a'); link.href = url.pathname + url.search + url.hash; link.textContent = item.label; links.append(link);
      }
      const narration = root.querySelector('[data-guide-audio]');
      narration.replaceChildren();
      attachSpeech(narration, step.speech, 'Ouvir esta etapa');
      root.querySelector('[data-guide-question]').hidden = !step.question;
      highlight(step.target);
    }
    function closeGuide(focus = false) {
      if (!guide || guide.hidden) return;
      stopVoice(); removeHighlight(); guide.hidden = true;
      delete root.dataset.guideOpen;
      if (focus) guideOpener?.focus();
    }
    root.querySelectorAll('[data-guide-open]').forEach(button => button.addEventListener('click', () => {
      if (!guide || !steps.length || button.disabled) return;
      stopVoice(); guideOpener = button; stepIndex = 0;
      root.dispatchEvent(new CustomEvent('azul:open'));
      guide.hidden = false; root.dataset.guideOpen = '1'; renderGuide();
      root.querySelector('[data-guide-next]').focus();
    }));
    root.querySelector('[data-guide-close]')?.addEventListener('click', () => closeGuide(true));
    root.querySelector('[data-guide-prev]')?.addEventListener('click', () => {
      if (stepIndex > 0) { stopVoice(); stepIndex--; renderGuide(); }
    });
    root.querySelector('[data-guide-next]')?.addEventListener('click', () => {
      if (stepIndex === steps.length - 1) { closeGuide(true); return; }
      stopVoice(); stepIndex++; renderGuide();
    });
    root.querySelector('[data-guide-question]')?.addEventListener('click', () => {
      const step = steps[stepIndex];
      if (!step?.question) return;
      closeGuide();
      root.dispatchEvent(new CustomEvent('azul:ask', {detail: {message: step.question, intent: step.intent}}));
    });
    root.addEventListener('keydown', event => {
      if (event.key === 'Escape' && guide && !guide.hidden) { closeGuide(true); event.stopImmediatePropagation(); }
    });
    root.addEventListener('pointermove', event => {
      if (event.pointerType === 'touch' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      const mascot = event.target.closest('.azul-drone') || event.target.closest('.azul-launcher')?.querySelector('.azul-drone');
      if (!mascot || !root.contains(mascot)) return;
      const bounds = mascot.getBoundingClientRect();
      const x = Math.max(-1, Math.min(1, (event.clientX - bounds.left - bounds.width / 2) / bounds.width));
      const y = Math.max(-1, Math.min(1, (event.clientY - bounds.top - bounds.height / 2) / bounds.height));
      mascot.style.setProperty('--look-x', `${x * 7}px`);
      mascot.style.setProperty('--look-y', `${y * 5}px`);
      mascot.style.setProperty('--look-tilt', `${x * 4}deg`);
    });
    root.addEventListener('pointerleave', () => root.querySelectorAll('.azul-drone').forEach(mascot => {
      for (const property of ['--look-x', '--look-y', '--look-tilt']) mascot.style.removeProperty(property);
    }));
    root.azulCompanion = {
      attachSpeech,
      clearAudio,
      closeGuide,
      stopVoice,
      thinking(value) { thinking = value; settleDrone(); },
      listening(value) { listening = value; settleDrone(); },
      speaking(value) { voicePlaying = value; settleDrone(); },
      useAudioContext(context) { speechContext = context; },
      react(value = 'wave') { clearTimeout(reactionTimer); droneState(value); reactionTimer = setTimeout(settleDrone, 2200); },
      stop() { root.azulVoice?.stop(); closeGuide(); stopVoice(); },
      clear() { root.azulVoice?.stop(); closeGuide(); clearAudio(); clearTimeout(reactionTimer); thinking = false; settleDrone(); }
    };
    window.addEventListener('pagehide', () => root.azulCompanion.clear());
    document.addEventListener('visibilitychange', () => { if (document.hidden) stopVoice(); });
    droneState('idle');
  });
})();
