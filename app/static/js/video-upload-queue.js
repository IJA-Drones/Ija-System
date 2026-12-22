/* Persistent video delivery. Runs on every authenticated page, including Firefox 92. */
(() => {
  'use strict';
  const CHUNK_BYTES = 16 * 1024 * 1024;
  const CHUNK_IDLE_MS = 60000;
  const missingSessionCode = 'video_upload_session_missing';
  const cancelledCode = 'video_upload_cancelled';
  const queueMessage = position => `Seu vídeo está na posição ${position} da fila. O envio começará automaticamente quando houver uma vaga. Você pode continuar usando o Sistema. Mantenha o Sistema aberto.`;
  const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');

  function checkCancellation(payload) {
    // Status can report an interruption in a successful response, whereas
    // an interrupted write returns the same code with HTTP 409.
    if (payload?.code === cancelledCode) {
      throw Object.assign(new Error(payload.error || 'Envio interrompido. O vídeo foi mantido neste aparelho.'), {code:cancelledCode});
    }
    return payload;
  }

  function sendChunk({item, index, blob, progress, requests, csrfToken, signal}) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('PUT', `/api/video-upload-sessions/${item.sessionId}/chunks/${index}`);
      xhr.setRequestHeader('X-Video-Queue', '1');
      xhr.setRequestHeader('Content-Type', item.type || 'application/octet-stream');
      xhr.setRequestHeader('X-CSRFToken', csrfToken);
      Object.entries(item.editHeaders || {}).forEach(([key, value]) => xhr.setRequestHeader(key, value));

      let idleTimer, sentBytes = 0;
      const watchProgress = () => {
        clearTimeout(idleTimer);
        idleTimer = setTimeout(() => xhr.abort(), CHUNK_IDLE_MS);
      };
      const abort = () => xhr.abort();
      const cleanup = () => {
        clearTimeout(idleTimer);
        signal?.removeEventListener('abort', abort);
        requests.delete(xhr);
      };
      xhr.upload.onprogress = event => {
        if (event.loaded > sentBytes) {
          sentBytes = event.loaded;
          watchProgress();
        }
        if (event.lengthComputable) progress(event.loaded);
      };
      xhr.onerror = xhr.onabort = xhr.ontimeout = () => {
        cleanup();
        reject(new Error('Conexão interrompida.'));
      };
      xhr.onload = () => {
        cleanup();
        let payload = {};
        try { payload = JSON.parse(xhr.responseText); } catch (_) { /* handled below */ }
        if (xhr.status >= 200 && xhr.status < 300 && payload.success) resolve(payload);
        else reject(Object.assign(new Error(payload.error || payload.message || 'Não foi possível enviar esta parte do vídeo.'), {status: xhr.status, code: payload.code}));
      };

      signal?.addEventListener('abort', abort);
      requests.add(xhr);
      watchProgress();
      try { xhr.send(blob); }
      catch (error) { cleanup(); reject(error); }
    });
  }

  async function retryUpload(item, api) {
    if (item.cancelled && item.resumed) throw new Error(item.message);
    if (item.sessionId && !item.cancelled) {
      try {
        const state = checkCancellation(await api.status(item.sessionId));
        if (state.status !== 'error') {
          return {state:'paused', nextAt:0, message:'Consultando as partes já recebidas para retomar o envio.'};
        }
        if (item.resumed) throw new Error(state.error || 'Este envio foi encerrado no servidor.');
        await api.cancel(item.sessionId);
      } catch (error) {
        if (item.resumed || ![missingSessionCode, cancelledCode].includes(error.code)) throw error;
      }
    }
    return {sessionId:null, clientId:newId(), state:'waiting', completionRequested:false, cancelled:false,
      restarts:0, progress:0, nextAt:0, message:'Preparando nova tentativa com o vídeo salvo neste aparelho.'};
  }

  function createRunner({store, api, userId, owner, tabId, changed = () => {}, completed = () => {}, activity = () => {}, wake = () => {}}) {
    const running = new Set();
    let stopped = false, ticking = false;
    let initChain = Promise.resolve();
    const report = async (id, patch) => {
      if (stopped) return;
      await store.updateOwned(id, owner, patch);
      changed();
    };
    async function step(item) {
      let heartbeat, interruption, continueNow = false;
      function watchTransfer(sending) {
        const controller = new AbortController();
        heartbeat = setInterval(async () => {
          store.renew(item.id, owner).catch(() => {});
          if (sending) activity();
          try {
            checkCancellation(await api.status(item.sessionId));
          } catch (error) {
            // An unavailable heartbeat is not grounds to abort a working upload.
            if (error.code === cancelledCode) {
              interruption = error;
              controller.abort();
            }
          }
        }, 20000);
        return controller;
      }
      try {
        if (!item.sessionId) {
          // Preserve selection order on this control even when several videos
          // are added together. Only admission is serialized, not file transfer.
          const initialize = initChain.then(async () => {
            if (stopped) throw new Error('Navigation');
            const created = checkCancellation(await api.init(item));
            item = {...item, sessionId: created.session_id};
            await report(item.id, {sessionId: item.sessionId});
          });
          initChain = initialize.catch(() => {});
          await initialize;
        }
        const state = checkCancellation(await api.status(item.sessionId));
        if (state.status === 'success') {
          if (!state.job_id || !state.media_url || Number(state.os_id) !== Number(item.osId)) {
            throw Object.assign(new Error('Não foi possível confirmar o vínculo do vídeo com esta OS. O arquivo foi mantido neste aparelho.'), {fatal:true});
          }
          // Only the exact job/session confirmation may release the local source.
          await store.finish(item.id, owner, {state: 'success', progress: 100,
            message: 'Vídeo disponível no Skybox e vinculado à OS.', mediaUrl: state.media_url});
          completed({...state, os_id: item.osId});
          changed();
          return;
        }
        if (state.status === 'error') {
          await report(item.id, {state: 'error', message: state.error || 'Não foi possível concluir o envio. O vídeo foi mantido neste aparelho. Tente novamente.'});
          return;
        }
        if (state.job_id) {
          await report(item.id, {state: 'processing', message: state.message || 'Vídeo recebido. Preparando envio ao Skybox.', progress: Math.min(99, Math.round(80 + (state.progress || 0) * 0.19))});
          return;
        }
        if (state.status === 'waiting') {
          await report(item.id, {state: 'waiting', position: state.queue_position, message: state.message || queueMessage(state.queue_position)});
          activity();
          return;
        }
        if (state.operation_in_progress) {
          await report(item.id, {state: item.completionRequested ? 'processing' : 'sending',
            message: state.message || 'Aguardando a confirmação da parte enviada.', nextAt: Date.now() + 3000});
          return;
        }
        const received = new Set(state.received_chunks || []);
        const parts = Math.ceil(item.size / CHUNK_BYTES);
        let index = 0;
        while (index < parts && received.has(index)) index++;
        // Navigation can interrupt a chunk. The server is the source of truth
        // for acknowledged parts; never advance from an in-flight percentage.
        if (index < parts) {
          const blob = await store.file(item.id);
          if (!blob) throw Object.assign(new Error('O arquivo salvo neste aparelho não foi encontrado. Selecione o vídeo novamente.'), {fatal: true});
          await report(item.id, {state: 'sending', message: 'Enviando vídeo. Você pode continuar usando o Sistema. Mantenha o Sistema aberto.'});
          const start = index * CHUNK_BYTES;
          const response = await api.chunk(item, index, blob.slice(start, Math.min(item.size, start + CHUNK_BYTES)), loaded => {
            const progress = Math.min(79, Math.round((start + loaded) / item.size * 80));
            changed({id: item.id, progress});
            activity();
          }, watchTransfer(true));
          checkCancellation(response);
          await report(item.id, {state: 'sending', progress: Math.min(80, Math.round(Math.min(item.size, start + CHUNK_BYTES) / item.size * 80)), nextAt: 0});
          continueNow = true;
        } else {
          item = {...item, completionRequested:true};
          await report(item.id, {state: 'processing', completionRequested:true, progress: 80, message: 'Vídeo recebido. Preparando envio ao Skybox.'});
          checkCancellation(await api.complete(item, watchTransfer(false)));
        }
      } catch (error) {
        if (stopped) return;
        if (interruption || error.code === cancelledCode) {
          await report(item.id, {state:'error', cancelled:true, message:(interruption || error).message});
        } else if (error.code === missingSessionCode && !item.resumed && !item.completionRequested && (item.restarts || 0) < 2) {
          // A missing temporary session cannot be resumed. Keep the source and
          // explicitly restart only this known-lost session with a fresh ID.
          await report(item.id, {sessionId: null, clientId: newId(), restarts:(item.restarts || 0) + 1, state: 'waiting', progress: 0,
            message: 'O servidor interrompeu o envio. Reiniciando com o vídeo salvo neste aparelho.', nextAt: Date.now() + 3000});
        } else if (error.code === 'video_upload_processing') {
          // A different page already submitted this session. Await that exact job.
          await report(item.id, {state: 'processing', completionRequested: true, message: error.message, nextAt: Date.now() + 3000});
        } else if (['video_upload_busy', 'video_upload_queued'].includes(error.code)) {
          await report(item.id, {state: error.code === 'video_upload_busy' ? 'sending' : 'waiting', message: error.message, nextAt: Date.now() + 3000});
        } else if (error.fatal || [400, 401, 403, 404, 409, 413, 415, 422].includes(error.status)) {
          await report(item.id, {state: 'error', message: error.message});
        } else {
          // Network/5xx/uncertain completion: query the same session next time,
          // never submit a second job or throw away the selected file.
          await report(item.id, {state: 'paused', message: 'Conexão instável. Seu vídeo continua salvo neste aparelho. O envio será retomado automaticamente. Mantenha o Sistema aberto.', nextAt: Date.now() + 5000});
        }
      } finally {
        clearInterval(heartbeat);
        await store.release(item.id, owner).catch(() => {});
        running.delete(item.id);
        if (continueNow && !stopped) wake();
      }
    }
    return {
      async tick() {
        if (stopped || ticking) return;
        ticking = true;
        try {
          const items = (await store.list()).sort((a,b) => (a.localOrder || a.createdAt || 0) - (b.localOrder || b.createdAt || 0));
          for (const item of items) {
            if (running.has(item.id) || ['success', 'error', 'verifying'].includes(item.state) || item.nextAt > Date.now()) continue;
            if (await store.claim(item.id, owner, tabId)) {
              running.add(item.id);
              void step(item);
            }
          }
        } finally { ticking = false; }
      },
      stop() { stopped = true; },
      running,
    };
  }
  // The runner is also exercised with injected storage and transport in Node.
  window.IjaVideoQueueCore = {createRunner, queueMessage, sendChunk, retryUpload, CHUNK_BYTES, CHUNK_IDLE_MS};
  const widget = document.getElementById('globalVideoUploadStatus');
  if (!widget || !widget.dataset.userId) return;
  const userId = widget.dataset.userId;
  const owner = newId();
  let tabId;
  try { tabId = sessionStorage.getItem('videoUploadTabId') || newId(); sessionStorage.setItem('videoUploadTabId', tabId); }
  catch (_) { tabId = owner; }
  const list = document.getElementById('globalVideoUploadList');
  const toggle = document.getElementById('globalVideoUploadToggle');
  toggle?.addEventListener('click', () => {
    list.hidden = !list.hidden;
    toggle.textContent = list.hidden ? 'Mostrar' : 'Recolher';
    toggle.setAttribute('aria-expanded', String(!list.hidden));
  });
  const requests = new Set();
  let leaving = false, rendering = false;
  const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || '';
  const database = new Promise((resolve, reject) => {
    const open = indexedDB.open(`system-video-queue-${userId}`, 1);
    open.onupgradeneeded = () => { open.result.createObjectStore('items', {keyPath: 'id'}); open.result.createObjectStore('files'); };
    open.onsuccess = () => { open.result.onversionchange = () => open.result.close(); resolve(open.result); };
    open.onerror = () => reject(open.error);
    open.onblocked = () => reject(new Error('Feche outras abas antigas e tente novamente.'));
  });
  // Surface storage unavailability through enqueue, without an unhandled rejection.
  database.catch(() => {});
  async function transaction(stores, mode, action) {
    const db = await database;
    return new Promise((resolve, reject) => {
      const tx = db.transaction(stores, mode);
      let result;
      tx.oncomplete = () => resolve(result);
      tx.onabort = tx.onerror = () => reject(tx.error || new Error('Não foi possível salvar o vídeo neste aparelho.'));
      action(tx, value => { result = value; });
    });
  }
  function mutate(id, action) {
    return transaction(['items'], 'readwrite', (tx, done) => {
      const table = tx.objectStore('items'), get = table.get(id);
      get.onsuccess = () => { const item = get.result; if (item) action(item, table, done); };
    });
  }
  const store = {
    list: () => transaction(['items'], 'readonly', (tx, done) => { tx.objectStore('items').getAll().onsuccess = e => done(e.target.result); }),
    file: id => transaction(['files'], 'readonly', (tx, done) => { tx.objectStore('files').get(id).onsuccess = e => done(e.target.result); }),
    claim: (id, who, tab) => mutate(id, (item, table, done) => {
      // Another tab may have recorded the interruption since list() returned.
      if (item.cancelled) return done(false);
      if (!item.owner || item.owner === who || item.tabId === tab || item.leaseUntil < Date.now()) {
        Object.assign(item, {owner: who, tabId: tab, leaseUntil: Date.now() + 60000}); table.put(item); done(true);
      } else done(false);
    }),
    updateOwned: (id, who, patch) => mutate(id, (item, table) => { if (item.owner === who) table.put({...item, ...patch}); }),
    renew: (id, who) => mutate(id, (item, table) => { if (item.owner === who) table.put({...item, leaseUntil: Date.now() + 60000}); }),
    release: (id, who) => mutate(id, (item, table) => { if (item.owner === who) table.put({...item, owner: null, leaseUntil: 0}); }),
    finish: (id, who, patch) => transaction(['items', 'files'], 'readwrite', (tx, done) => {
      const table = tx.objectStore('items');
      table.get(id).onsuccess = e => {
        if (e.target.result?.owner !== who) return;
        table.put({...e.target.result, ...patch}); tx.objectStore('files').delete(id); done(true);
      };
    }),
  };
  async function json(url, options = {}, controller = new AbortController()) {
    requests.add(controller);
    const longPost = options.method === 'POST' && /\/(complete|retomar)$/.test(url);
    const timer = setTimeout(() => controller.abort(), longPost ? 180000 : 30000);
    try {
      const response = await fetch(url, {...options, signal: controller.signal, cache: 'no-store',
        headers: {'Accept': 'application/json', 'X-CSRFToken': csrf(), 'X-Video-Queue': '1', ...options.headers}});
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload.success) throw Object.assign(new Error(payload.error || payload.message || (response.redirected ? 'Sua sessão precisa ser renovada. Abra o Sistema novamente; o vídeo foi mantido neste aparelho.' : 'Não foi possível consultar o envio.')), {status: response.redirected ? 401 : response.status, code: payload.code});
      return payload;
    } finally { clearTimeout(timer); requests.delete(controller); }
  }
  const api = {
    init: item => json(`/api/os/${item.osId}/upload-video-background/init`, {method: 'POST', headers: {'Content-Type': 'application/json', ...item.editHeaders}, body: JSON.stringify({file_name: item.name, content_type: item.type,
      total_bytes: item.size, total_chunks: Math.ceil(item.size / CHUNK_BYTES), client_upload_id: item.clientId})}),
    status: sid => json(`/api/video-upload-sessions/${sid}/status`),
    complete: (item, controller) => json(`/api/video-upload-sessions/${item.sessionId}/complete`, {method: 'POST', headers: item.editHeaders}, controller),
    cancel: sid => json(`/api/video-upload-sessions/${sid}/cancel`, {method:'POST'}),
    chunk: (item, index, blob, progress, controller) => sendChunk({item, index, blob, progress, requests, csrfToken:csrf(), signal:controller.signal}),
  };
  const node = (tag, cls, text) => { const el = document.createElement(tag); el.className = cls; if (text) el.textContent = text; return el; };
  async function render(live) {
    if (leaving) return;
    if (live) {
      const bar = document.getElementById(`video-queue-progress-${live.id}`);
      if (bar) { bar.style.width = `${live.progress}%`; bar.textContent = `${live.progress}%`; bar.setAttribute('aria-valuenow', String(live.progress)); }
      return;
    }
    if (rendering) return;
    rendering = true;
    try {
      const items = (await store.list()).sort((a,b) => (a.localOrder || a.createdAt) - (b.localOrder || b.createdAt));
      list.replaceChildren();
      widget.classList.toggle('d-none', !items.length);
      const count = document.getElementById('globalVideoUploadCount');
      if (count) count.textContent = String(items.filter(item => item.state !== 'success').length);
      items.forEach(item => {
        const card = node('div', 'video-queue-item');
        const heading = node('div', 'd-flex justify-content-between gap-2');
        const label = item.cancelled ? 'Interrompido' : ({
          waiting:'Na fila', sending:'Enviando', processing:'Processando', paused:'Aguardando conexão',
          error:'Precisa de atenção', success:'Concluído',
        })[item.state] || 'Preparando';
        heading.append(node('strong', 'small', `OS ${item.osId}`), node('span', 'small', label));
        const file = node('div', 'small text-break', item.name);
        const message = node('div', 'global-video-upload-message', item.message);
        message.setAttribute('role', 'status');
        const progress = node('div', 'progress mt-2');
        const bar = node('div', 'progress-bar', `${item.progress || 0}%`);
        bar.id = `video-queue-progress-${item.id}`; bar.style.width = `${item.progress || 0}%`;
        bar.setAttribute('role','progressbar'); bar.setAttribute('aria-label',`Envio do vídeo da OS ${item.osId}`);
        bar.setAttribute('aria-valuemin','0'); bar.setAttribute('aria-valuemax','100'); bar.setAttribute('aria-valuenow',String(item.progress || 0));
        progress.append(bar); card.append(heading, file, message, progress);
        if (item.state === 'error') {
          const retry = node('button', 'btn btn-sm btn-primary mt-2', item.cancelled ? 'Enviar novamente' : 'Tentar novamente'); retry.type = 'button';
          retry.onclick = async () => {
            retry.disabled = true;
            try {
              const patch = await retryUpload(item, api);
              await mutate(item.id, (saved, table) => {
                if (saved.state === 'error' && saved.clientId === item.clientId) table.put({...saved, ...patch, owner:null});
              });
              render(); runner.tick();
            } catch (error) { message.textContent = error.message; retry.disabled = false; }
          };
          if (!(item.cancelled && item.resumed)) card.append(retry);
          const discard = node('button', 'btn btn-sm btn-outline-secondary mt-2 ms-2', 'Remover da fila'); discard.type = 'button';
          discard.onclick = async () => {
            if (!window.confirm('Remover este envio da fila? A cópia temporária será descartada. Mantenha o arquivo original para enviar novamente.')) return;
            discard.disabled = true;
            try {
              if (item.sessionId && !item.cancelled) await api.cancel(item.sessionId);
              await transaction(['items','files'], 'readwrite', tx => {
                const table = tx.objectStore('items');
                table.get(item.id).onsuccess = e => {
                  // An explicit retry in another tab reuses this file under a new client ID.
                  const saved = e.target.result;
                  if (saved?.state !== 'error' || saved.clientId !== item.clientId) return;
                  table.delete(item.id);
                  tx.objectStore('files').delete(item.id);
                };
              });
              render();
            } catch (error) { message.textContent = error.message; discard.disabled = false; }
          };
          card.append(discard);
        }
        if (item.state === 'success') {
          const close = node('button', 'btn btn-sm btn-outline-secondary mt-2', 'Fechar'); close.type = 'button';
          close.onclick = async () => { await transaction(['items'], 'readwrite', tx => tx.objectStore('items').delete(item.id)); render(); };
          card.append(close);
        }
        list.append(card);
      });
      window.dispatchEvent(new CustomEvent('system:video-queue-updated', {detail: items}));
    } catch (_) { /* enqueue reports storage failures without claiming the source is safe */ }
    finally { rendering = false; }
  }
  const runner = createRunner({store, api, userId, owner, tabId, changed: render,
    wake: () => setTimeout(() => runner.tick().catch(() => {}), 0),
    activity: () => document.dispatchEvent(new Event('ija:video-upload-progress')),
    completed: payload => window.dispatchEvent(new CustomEvent('ija:video-upload-complete', {detail: payload}))});
  async function saveLocalVideo(file, osId, details) {
    if (!file?.size) throw new Error('Selecione um vídeo válido antes de enviar.');
    let duplicate = false;
    await transaction(['items','files'], 'readwrite', (tx) => {
      const table = tx.objectStore('items');
      const files = tx.objectStore('files');
      table.getAll().onsuccess = e => {
        const now = Date.now();
        const previous = e.target.result.find(item => item.id === details.id);
        const replaceDraft = previous?.state === 'verifying' && (previous.tabId === tabId || previous.leaseUntil < now);
        duplicate = e.target.result.some(item => Number(item.osId) === Number(osId) && item.state !== 'success'
          && !(item.id === details.id && replaceDraft));
        if (duplicate) { tx.abort(); return; }
        const localOrder = e.target.result.reduce((max, item) => Math.max(max, item.localOrder || 0), 0) + 1;
        table.put({localOrder, userId, osId:Number(osId), name:file.name, type:file.type || 'application/octet-stream',
          size:file.size, createdAt:now, progress:0, ...details});
        files.put(file, details.id);
      };
    }).catch(() => { throw new Error(duplicate ? 'Já existe um vídeo pendente para esta OS neste navegador.' : 'Não foi possível guardar o vídeo neste aparelho. Verifique o espaço disponível.'); });
    if (navigator.storage?.persist) navigator.storage.persist().catch(() => {});
  }

  window.SystemVideoQueue = {
    async enqueue(file, osId, editHeaders = {}) {
      const id = newId();
      await saveLocalVideo(file, osId, {id, clientId:id, editHeaders, state:'waiting',
        message:'Vídeo salvo neste aparelho. Consultando uma vaga para envio.'});
      await render(); void runner.tick(); return id;
    },
    async resume(file, url) {
      const manifest = await json(url);
      if (file.size !== manifest.total_bytes || manifest.part_size !== CHUNK_BYTES) {
        throw new Error('O tamanho do arquivo não corresponde ao vídeo registrado.');
      }
      const hashes = {};
      for (const index of manifest.received_chunks) {
        const start = index * CHUNK_BYTES;
        const hash = await crypto.subtle.digest('SHA-256', await file.slice(start, start + CHUNK_BYTES).arrayBuffer());
        hashes[index] = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
      }
      const sid = manifest.session_id, id = 'resume-' + sid;
      const attempt = newId();
      await saveLocalVideo(file, manifest.os_id, {id, clientId:sid, sessionId:sid, resumed:true,
        state:'verifying', owner:attempt, tabId, leaseUntil:Date.now() + 120000,
        message:'Verificando as partes gravadas no servidor.'});
      try {
        await json(url, {method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({size:file.size, name:file.name, hashes})});
        await mutate(id, (item, table) => {
          if (item.owner === attempt) table.put({...item, owner:null, leaseUntil:0, state:'waiting',
            message:'Arquivo verificado. Consultando as partes restantes.'});
        });
      } catch (error) {
        await transaction(['items','files'], 'readwrite', tx => {
          const table = tx.objectStore('items'), entry = table.get(id);
          entry.onsuccess = () => {
            if (entry.result?.owner !== attempt) return;
            table.delete(id); tx.objectStore('files').delete(id);
          };
        });
        throw error;
      }
      await render(); void runner.tick();
    },
    list: store.list,
  };
  setInterval(() => runner.tick().catch(() => {}), 2000);
  window.addEventListener('online', () => runner.tick().catch(() => {}));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { render(); runner.tick().catch(() => {}); } });
  window.addEventListener('pagehide', () => {
    leaving = true; runner.stop(); requests.forEach(request => request.abort());
    runningRelease();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
  function runningRelease() { runner.running.forEach(id => store.release(id, owner).catch(() => {})); }
  render(); runner.tick().catch(() => {});
})();
