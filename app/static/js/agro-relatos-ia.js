(() => {
  'use strict';
  const page = document.querySelector('.relatos-ia');
  if (!page) return;
  const signal = document.getElementById('ri-sinal');
  const refresh = document.getElementById('ri-atualizar');
  const confirmation = document.getElementById('ri-confirmar');
  const proceed = document.getElementById('ri-prosseguir');
  const code = () => document.getElementById('ri-codigo');
  let pendingForm;
  let timer;
  let fetching = false;
  let stopped = false;

  const live = document.getElementById('ri-live');
  const drone = document.getElementById('ri-drone');
  const watch = document.getElementById('ri-assistir');
  const viewer = live.querySelector('.ri-visor');
  const screen = viewer.querySelector('canvas');
  const enlarge = document.getElementById('ri-ampliar');
  const state = document.getElementById('ri-live-estado');
  const fps = document.getElementById('ri-fps');
  const avcRetryDelays = [5000, 15000, 45000];
  const paints = [];
  let fpsTimer;
  let session;

  // Count canvas draws only, never requests or the sender's nominal rate.
  function measureFps(format) {
    const now = performance.now();
    if (!fpsTimer) {
      const details = () => format + ' · ' + screen.width + ' × ' + screen.height;
      fps.textContent = details();
      const start = now;
      fpsTimer = setInterval(() => {
        const end = performance.now();
        const from = Math.max(start, end - 3000);
        if (end - from < 1000) return;
        while (paints.length && paints[0] <= from) paints.shift();
        const rate = 1000 * paints.length / (end - from);
        fps.textContent = details() + ' · '
          + rate.toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' fps';
      }, 500);
    }
    paints.push(now);
  }

  function liveStatus(status) {
    if (viewer.dataset.sinal === status) return;
    viewer.dataset.sinal = status;
    const label = { ativo: 'AO VIVO', espera: 'Aguardando piloto', perdido: 'Sem sinal' }[status];
    state.textContent = label || '';
    document.getElementById('ri-espera-texto').textContent = label || '';
    screen.hidden = status !== 'ativo';
    if (screen.hidden) {
      screen.width = 0;
      clearInterval(fpsTimer);
      fpsTimer = null;
      paints.length = 0;
      fps.textContent = '';
    }
  }

  function cancelFrames(current, keep) {
    clearTimeout(current.poll);
    for (const [request, timeout] of current.requests) {
      if (request === keep) continue;
      clearTimeout(timeout);
      request.abort();
      current.requests.delete(request);
    }
  }

  function stopLive() {
    if (!session) return;
    cancelFrames(session);
    clearTimeout(session.expiry);
    session.video?.close();
    session = null;
    if (document.fullscreenElement === viewer) document.exitFullscreen().catch(() => {});
    liveStatus('');
    viewer.hidden = true;
    watch.hidden = false;
  }

  // Leave a small margin for jitter while polling less often for slow or stalled senders.
  function frameCadence(response, age) {
    if (!(age >= 0 && age < 4000)) return 1000;
    const hint = Number(response.headers.get('X-Frame-Interval-Ms'));
    const interval = hint >= 60 && hint <= 400 ? hint : 84;
    if (age > interval + 100) return Math.min(800, Math.max(interval, age / 2));
    return Math.max(70, Math.round(interval * .88));
  }

  // Start times stay spaced even when several requests finish at once. Overlap
  // only when a fresh image and a server ordering guarantee are both available.
  function scheduleFrame(current) {
    if (current !== session || document.hidden) return;
    clearTimeout(current.poll);
    // A slow JPEG download must get a chance to finish before requesting
    // more frames. Already queued replies may still supersede it.
    if (current.decoding.has(current.target)) return;
    const parallel = current.revision !== null && !screen.hidden && current.cadence < 500;
    const limit = current.video ? current.videoRequests : (parallel ? 4 : 1);
    if (current.requests.size >= limit) return;
    const due = current.sent + current.cadence;
    const delay = Math.max(due, current.retryAt) - performance.now();
    current.poll = setTimeout(() => nextFrame(current), Math.max(0, Math.ceil(delay)));
  }

  function loseSignal(current) {
    if (current !== session) return;
    clearTimeout(current.expiry);
    current.video?.close();
    current.video = null;
    current.target = null;
    current.cadence = 1000;
    liveStatus('perdido');
    scheduleFrame(current);
  }

  // Monotonic timestamps are comparable only within the same server boot.
  // Discard every request from the old clock before learning a fresh baseline.
  function expireLive(current) {
    if (current !== session) return;
    cancelFrames(current);
    current.decoding.clear();
    current.revision = current.etag = null;
    loseSignal(current);
  }

  function paint(image, format) {
    const width = image.displayWidth || image.width;
    const height = image.displayHeight || image.height;
    if (screen.width !== width) screen.width = width;
    if (screen.height !== height) screen.height = height;
    screen.getContext('2d').drawImage(image, 0, 0);
    measureFps(format);
    liveStatus('ativo');
  }

  function requestHeaders(current) {
    const headers = current.etag ? { 'If-None-Match': current.etag } : {};
    if (current.avc) headers['X-Live-Video'] = 'avc';
    if (current.video && current.video.after !== null) {
      headers['X-Live-Stream'] = current.video.stream;
      headers['X-Live-After'] = String(current.video.after);
    }
    return headers;
  }

  function fallbackToJpeg(current) {
    if (current !== session || !current.avc) return;
    current.avc = false;
    // Keep polling for JPEGs. A transient decode error can recover without
    // asking the pilot to restart. Bound retries for incompatible decoders.
    const delay = avcRetryDelays[current.avcFailures++];
    current.avcRetryAt = delay ? performance.now() + delay : Infinity;
    cancelFrames(current);
    loseSignal(current);
    current.cadence = 100;
    scheduleFrame(current);
  }

  async function receiveVideo(current, stream, response, sent, age, request) {
    if (!current.avc) return;
    const rtt = performance.now() - sent;
    // The server can announce AVC before a keyframe is available. Keep a
    // fresh JPEG on screen in the meantime, without extending its expiry.
    if (!current.video && !screen.hidden && response.status === 204) {
      current.cadence = 180;
      return;
    }
    if (current.video?.stream !== stream) {
      cancelFrames(current, request);
      if (current.video || !screen.hidden) loseSignal(current);
      current.etag = current.target = null;
      let firstPaint;
      const player = new window.AgroLiveVideo(stream, image => {
        if (current !== session || current.video !== player || document.hidden) return;
        paint(image, 'H.264');
        // Only a sustained stream earns another set of automatic attempts.
        if (current.avcFailures) {
          const now = performance.now();
          if (firstPaint === undefined) firstPaint = now;
          if (now - firstPaint >= 30000) current.avcFailures = 0;
        }
      }, () => {
        if (current.video === player) fallbackToJpeg(current);
      });
      current.video = player;
      current.expiry = setTimeout(() => expireLive(current), 4000);
    }
    current.videoRequests = current.revision !== null && rtt >= 250 && age < 500 ? 2 : 1;
    current.cadence = age > 500 ? 450 : Math.min(300, Math.max(150, Math.round(rtt * .55)));
    if (response.status === 204) return;
    const player = current.video;
    try {
      const limit = 8 * (192 * 1024 + 8);
      if (response.headers.get('Content-Type') !== 'application/octet-stream'
          || Number(response.headers.get('Content-Length')) > limit) throw new Error();
      const buffer = await response.arrayBuffer();
      if (request.signal.aborted || current !== session || current.video !== player || document.hidden) return;
      const remaining = 4000 - age - (performance.now() - sent);
      if (remaining > 0 && player.push(buffer)) {
        clearTimeout(current.expiry);
        current.expiry = setTimeout(() => expireLive(current), remaining);
      }
    } catch {
      if (!request.signal.aborted && current.video === player) fallbackToJpeg(current);
    }
  }

  async function nextFrame(current) {
    if (current !== session || document.hidden) return;
    // Renegotiate on an ordinary poll only. A hidden or stopped viewer never
    // owns a retry timer that could resume the session after the user leaves.
    const sent = current.sent = performance.now();
    if (sent >= current.avcRetryAt) {
      cancelFrames(current);
      current.avcRetryAt = Infinity;
      current.avc = true;
      current.warmUntil = sent + 4000;
    }
    const request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 3800);
    current.requests.set(request, timeout);
    // The first IDR can arrive just after the viewer handshake. Check for
    // it promptly, then return to a slow idle poll if the pilot stays offline.
    if (screen.hidden && !current.video) current.cadence = current.avc && sent < current.warmUntil ? 180 : 1000;
    scheduleFrame(current);
    let decoding;
    try {
      const response = await fetch(current.url, {
        headers: requestHeaders(current),
        credentials: 'same-origin', cache: 'no-store', redirect: 'manual', signal: request.signal
      });
      if (current !== session || request.signal.aborted) return;
      if ([401, 403].includes(response.status) || response.type === 'opaqueredirect') return loseAccess();
      if (response.status === 404) {
        stopLive();
        signal.textContent = 'Drone indisponível.';
        return update();
      }
      if (response.status === 429) {
        // A successful response already in transit must not cancel this cooldown.
        current.retryAt = performance.now() + 1000;
        return;
      }
      if (response.status !== 200 && response.status !== 204) throw new Error();
      // The server assigns nanosecond revisions under its shared lock. Request
      // order and the opaque JPEG ETags cannot order replies across workers.
      const raw = response.headers.get('X-Live-Revision');
      const revision = /^\d{1,20}$/.test(raw) ? BigInt(raw) : null;
      if (current.revision !== null) {
        if (revision === null) return expireLive(current);
        if (revision <= current.revision) {
          // Waiting for the pilot has no active image expiry timer.
          if (performance.now() - current.revisedAt >= 4000) return expireLive(current);
          return request.abort();
        }
      }
      current.revision = revision;
      current.revisedAt = performance.now();
      const tag = response.headers.get('ETag');
      const age = Number(response.headers.get('X-Frame-Age-Ms') ?? NaN);
      const stream = response.headers.get('X-Live-Stream');
      if (stream && current.avc) {
        await receiveVideo(current, stream, response, sent, age, request);
        return;
      }
      if (current.video) {
        cancelFrames(current, request);
        loseSignal(current);
      }
      if (response.status === 204 && !tag) {
        if (!screen.hidden) loseSignal(current);
        return;
      }
      if (!tag || !(age >= 0 && age < 4000)) throw new Error();
      current.cadence = frameCadence(response, age);
      current.target = tag;
      if (response.status === 204) return;
      if (response.headers.get('Content-Type') !== 'image/jpeg') throw new Error();
      if (tag === current.etag || current.decoding.has(tag)) return request.abort();
      decoding = tag;
      current.decoding.set(tag, request);
      clearTimeout(current.poll);
      const frame = await createImageBitmap(await response.blob());
      try {
        const remaining = 4000 - age - (performance.now() - sent);
        if (current !== session || document.hidden || request.signal.aborted || remaining <= 0
            || tag !== current.target || tag === current.etag) return;
        paint(frame, 'JPEG');
        current.etag = tag;
        clearTimeout(current.expiry);
        current.expiry = setTimeout(() => expireLive(current), remaining);
      } finally {
        frame.close();
      }
    } catch {
      if (current === session && current.requests.has(request)) {
        current.cadence = 1000;
        if (screen.hidden) liveStatus('perdido');
      }
    } finally {
      clearTimeout(timeout);
      current.requests.delete(request);
      if (decoding && current.decoding.get(decoding) === request) current.decoding.delete(decoding);
      scheduleFrame(current);
    }
  }

  watch.addEventListener('click', () => {
    if (!drone.value || stopped || session || document.hidden) return;
    document.getElementById('ri-live-nome').textContent = drone.selectedOptions[0].textContent;
    session = {
      url: drone.value, requests: new Map(), decoding: new Map(),
      revision: null, cadence: 1000, retryAt: 0, warmUntil: performance.now() + 4000,
      avcRetryAt: Infinity, avcFailures: 0,
    };
    watch.hidden = true;
    viewer.hidden = false;
    liveStatus('espera');
    const current = session;
    if (window.AgroLiveVideo) {
      window.AgroLiveVideo.supported().then(supported => {
        current.avc = supported;
        nextFrame(current);
      });
    } else nextFrame(current);
  });
  document.getElementById('ri-parar').addEventListener('click', stopLive);
  drone.addEventListener('change', stopLive);
  window.addEventListener('pagehide', stopLive);
  enlarge.hidden = !document.fullscreenEnabled;
  enlarge.addEventListener('click', async () => {
    try {
      if (document.fullscreenElement === viewer) await document.exitFullscreen();
      else await viewer.requestFullscreen();
    } catch {
      signal.textContent = 'Tela cheia indisponível.';
    }
  });
  viewer.addEventListener('fullscreenchange', () => {
    const full = document.fullscreenElement === viewer;
    enlarge.title = full ? 'Sair da tela cheia' : 'Tela cheia';
    enlarge.setAttribute('aria-label', enlarge.title);
    enlarge.querySelector('i').className = full ? 'bi bi-fullscreen-exit' : 'bi bi-fullscreen';
  });

  function syncLive(incoming) {
    const next = incoming.getElementById('ri-drone');
    const selected = drone.value;
    live.hidden = incoming.getElementById('ri-live').hidden;
    if (drone.isEqualNode(next)) return;
    const stillLinked = [...next.options].some(item => item.value === selected);
    if (!stillLinked) stopLive();
    drone.hidden = next.hidden;
    drone.replaceChildren(...next.childNodes);
    watch.disabled = !drone.options.length;
    if (stillLinked) drone.value = selected;
  }

  page.addEventListener('change', (event) => {
    if (event.target.id === 'ri-tipo') event.target.form.requestSubmit();
  });

  page.addEventListener('click', (event) => {
    const close = event.target.closest('[data-fechar]');
    if (close) close.closest('dialog').close();
    const row = event.target.closest('[data-abrir]');
    if (!row || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    const dialog = document.getElementById(row.dataset.abrir);
    dialog.querySelector('img').src = row.href;
    dialog.showModal();
  });

  page.addEventListener('submit', (event) => {
    const form = event.target;
    if (!form.dataset.confirmar || form === pendingForm || event.defaultPrevented) return;
    event.preventDefault();
    pendingForm = form;
    const erase = form.dataset.confirmar === 'apagar';
    document.getElementById('ri-pergunta').textContent = erase
      ? 'Apagar este relato?' : 'Revogar o vínculo deste drone?';
    document.getElementById('ri-consequencia').textContent = erase
      ? 'O recorte será apagado e não poderá ser recuperado.'
      : 'A transmissão será encerrada para toda a equipe e o controle deixará de enviar relatos. Para vincular novamente, gere outro código.';
    proceed.textContent = erase ? 'Apagar relato' : 'Revogar vínculo';
    confirmation.showModal();
  });
  confirmation.addEventListener('close', () => { pendingForm = null; });
  proceed.addEventListener('click', () => {
    if (pendingForm?.dataset.confirmar === 'revogar') stopLive();
    pendingForm?.requestSubmit();
    confirmation.close();
  });

  function schedule() {
    clearTimeout(timer);
    if (!stopped && !document.hidden) timer = setTimeout(update, code() ? 6000 : 30000);
  }

  function expired() {
    const credential = code();
    return credential && Date.parse(credential.dataset.expira) <= Date.now();
  }

  function loseAccess() {
    if (stopped) return;
    stopped = true;
    clearTimeout(timer);
    stopLive();
    page.querySelectorAll('dialog[open]').forEach((dialog) => dialog.close());
    page.querySelector('.ri-paineis').remove();
    signal.textContent = 'Verifique sua sessão.';
    refresh.textContent = 'Reabrir';
  }

  // Preserve the code and any partially entered name. A manual review should
  // never jump to another crop, or trigger a second download of an unchanged list.
  async function update() {
    if (fetching || stopped || document.hidden) return;
    if (page.querySelector('dialog[open]')) return schedule();
    fetching = true;
    refresh.setAttribute('aria-busy', 'true');
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 12000);
    try {
      const response = await fetch(page.dataset.lista, {
        headers: { 'X-Requested-With': 'RelatosIA' },
        cache: 'no-store', redirect: 'manual', signal: abort.signal
      });
      if ([401, 403].includes(response.status) || response.type === 'opaqueredirect') return loseAccess();
      if (!response.ok) throw new Error();
      const template = document.createElement('template');
      template.innerHTML = await response.text();
      const incoming = template.content;
      if (!incoming.querySelector('#ri-caixa') || !incoming.querySelector('#ri-controles')) throw new Error();
      if (stopped || incoming.querySelector('.ri-paineis').dataset.conta !== page.querySelector('.ri-paineis').dataset.conta) {
        return loseAccess();
      }
      if (document.hidden || page.querySelector('dialog[open]')) return;
      syncLive(incoming);
      for (const id of ['ri-caixa', 'ri-controles']) {
        const current = document.getElementById(id);
        const next = incoming.getElementById(id);
        if (current.dataset.versao === next.dataset.versao) continue;
        const active = document.activeElement;
        const row = active.closest('[data-abrir]');
        if (current.contains(active) && !row) continue;
        current.replaceWith(next);
        if (row && id === 'ri-caixa') {
          const same = [...next.querySelectorAll('[data-abrir]')].find((link) => link.href === row.href);
          (same || refresh).focus({ preventScroll: true });
        }
      }
      const pairing = document.getElementById('ri-par');
      const nextPairing = incoming.getElementById('ri-par');
      const credential = code();
      const linked = credential && [...page.querySelectorAll('[data-vinculo]')]
        .some((device) => device.dataset.vinculo === credential.dataset.controle);
      if (pairing && !nextPairing) pairing.remove();
      else if (linked || expired()) {
        pairing.replaceWith(nextPairing);
        signal.textContent = linked ? 'Drone vinculado.' : 'Código expirado.';
        return;
      }
      signal.textContent = 'Atualizado às ' + new Date().toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo' });
    } catch {
      signal.textContent = 'Falha ao atualizar. Tentaremos novamente.';
    } finally {
      clearTimeout(timeout);
      refresh.removeAttribute('aria-busy');
      fetching = false;
      schedule();
    }
  }

  if (code()) {
    // The code is returned once by POST. Use the ordinary GET for refresh and back.
    history.replaceState(null, '', page.dataset.lista);
    const clearCode = () => {
      if (!expired()) return;
      code().querySelector('code').textContent = 'Expirado';
      update();
    };
    setTimeout(clearCode, Math.max(0, Date.parse(code().dataset.expira) - Date.now() + 100));
  }
  refresh.addEventListener('click', (event) => {
    if (stopped || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    update();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      stopLive();
      clearTimeout(timer);
    } else update();
  });
  window.addEventListener('online', update);
  window.addEventListener('pageshow', (event) => { if (event.persisted) location.replace(page.dataset.lista); });
  schedule();
})();
