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
  const paints = [];
  let fpsTimer;
  let session;

  // Count canvas draws only, never requests or the sender's nominal rate.
  function measureFps() {
    const now = performance.now();
    if (!fpsTimer) {
      const start = now;
      fpsTimer = setInterval(() => {
        const end = performance.now();
        const from = Math.max(start, end - 3000);
        if (end - from < 1000) return;
        while (paints.length && paints[0] <= from) paints.shift();
        const rate = 1000 * paints.length / (end - from);
        fps.textContent = rate.toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' fps';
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

  function stopLive() {
    if (!session) return;
    clearTimeout(session.poll);
    clearTimeout(session.expiry);
    session.request?.abort();
    session = null;
    if (document.fullscreenElement === viewer) document.exitFullscreen().catch(() => {});
    liveStatus('');
    viewer.hidden = true;
    watch.hidden = false;
  }

  // Aim just after the next publication. Limit fast senders and back off on stale frames.
  function frameCadence(response, age) {
    if (!(age >= 0 && age < 4000)) return 1000;
    const hint = Number(response.headers.get('X-Frame-Interval-Ms'));
    const interval = hint >= 80 && hint <= 400 ? hint : 100;
    if (age > interval + 100) return Math.min(800, Math.round(age / 2));
    return Math.max(85, interval - age + 15);
  }

  // One request at a time. Never paint a delayed response from a previous session.
  async function nextFrame(current) {
    if (current !== session || document.hidden) return;
    const request = current.request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 3800);
    const sent = performance.now();
    let cadence = 1000;
    try {
      const response = await fetch(current.url, {
        headers: current.etag ? { 'If-None-Match': current.etag } : {},
        credentials: 'same-origin', cache: 'no-store', redirect: 'manual', signal: request.signal
      });
      if (current !== session) return;
      if ([401, 403].includes(response.status) || response.type === 'opaqueredirect') return loseAccess();
      if (response.status === 404) {
        stopLive();
        signal.textContent = 'Drone indisponível.';
        return update();
      }
      const tag = response.headers.get('ETag');
      const age = Number(response.headers.get('X-Frame-Age-Ms') ?? NaN);
      if (response.status === 204) {
        if (!tag && !screen.hidden) {
          clearTimeout(current.expiry);
          liveStatus('perdido');
        }
        if (tag) cadence = frameCadence(response, age);
        return;
      }
      if (response.status !== 200 || response.headers.get('Content-Type') !== 'image/jpeg'
          || !tag || !(age >= 0 && age < 4000)) throw new Error();
      cadence = frameCadence(response, age);
      if (tag === current.etag) return;
      const frame = await createImageBitmap(await response.blob());
      try {
        const remaining = 4000 - age - (performance.now() - sent);
        if (current !== session || document.hidden || remaining <= 0) return;
        if (screen.width !== frame.width) screen.width = frame.width;
        if (screen.height !== frame.height) screen.height = frame.height;
        screen.getContext('2d').drawImage(frame, 0, 0);
        measureFps();
        current.etag = tag;
        liveStatus('ativo');
        clearTimeout(current.expiry);
        current.expiry = setTimeout(() => liveStatus('perdido'), remaining);
      } finally {
        frame.close();
      }
    } catch {
      cadence = 1000;
      if (current === session && screen.hidden) liveStatus('perdido');
    } finally {
      clearTimeout(timeout);
      if (current === session) {
        const elapsed = performance.now() - sent;
        const delay = screen.hidden ? 1000 : Math.max(0, cadence - elapsed);
        current.poll = setTimeout(() => nextFrame(current), delay);
      }
    }
  }

  watch.addEventListener('click', () => {
    if (!drone.value || stopped || session || document.hidden) return;
    document.getElementById('ri-live-nome').textContent = drone.selectedOptions[0].textContent;
    session = { url: drone.value };
    watch.hidden = true;
    viewer.hidden = false;
    liveStatus('espera');
    nextFrame(session);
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
      : 'O controle deixará de enviar relatos e transmitir a tela. Para vincular o drone novamente, gere outro código.';
    proceed.textContent = erase ? 'Apagar relato' : 'Revogar vínculo';
    confirmation.showModal();
  });
  confirmation.addEventListener('close', () => { pendingForm = null; });
  proceed.addEventListener('click', () => {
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
