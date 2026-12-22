const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../app/static/js/app-movel.js'), 'utf8');
const tick = () => new Promise(setImmediate);

async function mobile(hash = '', queued = [], extra = {}) {
  const listeners = new Map(), requests = [], rows = structuredClone(queued);
  const element = () => ({innerHTML: '', hidden: true, textContent: '', dataset: {},
    addEventListener() {}, querySelector: () => element(), querySelectorAll: () => []});
  const app = element(), toast = element(), buttons = new Map();
  app.dataset.vigilanciaEnabled = String(!!extra.vigilancia);
  app.querySelector = selector => {
    const node = element();
    node.addEventListener = (name, fn) => { if (name === 'click') buttons.set(selector, fn); };
    return node;
  };
  const config = {prefeituras: extra.prefeituras || [{id: 1, nome: 'Município Exemplo'}], catalogo: {}};
  const stored = new Map(Object.entries({config, prefeitura_id: extra.prefeituraId ?? 1, agente_token: 'cached-token',
    agente_usuario: {id: 5, tipo: 'agente_endemias'}, device_id: 'test-device', ...extra.cache})
    .map(([key, value]) => [key, JSON.stringify(value)]));
  const on = (name, handler) => listeners.set(name, [...(listeners.get(name) || []), handler]);
  const off = (name, handler) => listeners.set(name, (listeners.get(name) || []).filter(fn => fn !== handler));
  const db = {close() {}, transaction() {
    const tx = {objectStore: () => ({getAll: () => ({result: structuredClone(rows)}), put(item) {
      const index = rows.findIndex(row => row.id === item.id);
      if (index < 0) rows.push(structuredClone(item)); else rows[index] = structuredClone(item);
      return {};
    }})};
    queueMicrotask(() => tx.oncomplete?.()); return tx;
  }};
  const indexedDB = {open() {
    const request = {result: db}; queueMicrotask(() => request.onsuccess?.()); return request;
  }};
  const location = {hash};
  const document = {getElementById: id => id === 'app' ? app : id === 'toast' ? toast : element(), querySelector: () => null,
    addEventListener: on, removeEventListener: off,
    dispatchEvent: event => (listeners.get(event.type) || []).slice().forEach(fn => fn(event))};
  const context = {document, location, indexedDB, FormData, AbortSignal, URL, console,
    setTimeout: (...args) => setTimeout(...args).unref(), clearTimeout, setInterval, clearInterval,
    crypto: {randomUUID: () => 'test-uuid'},
    CustomEvent: class {constructor(type) {this.type = type;}},
    localStorage: {getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value), removeItem: key => stored.delete(key)},
    navigator: {onLine: true, geolocation: extra.geolocation, serviceWorker: {register: async () => ({})}},
    window: {indexedDB, location, scrollTo() {}, addEventListener: on, removeEventListener: off},
    fetch: async (url, options = {}) => {
      requests.push({url, method: options.method || 'GET'});
      if (extra.offline) throw new Error('offline');
      if (extra.respond && url !== '/api/mobile/config') return extra.respond(url, options.headers);
      return {ok: true, json: async () => url === '/api/mobile/config' ? config : {protocolo: 'DEMO-001'}};
    }};
  vm.runInNewContext(source, context);
  await tick(); await tick();
  return {app, requests, rows, stored, buttons, toast};
}

for (const offline of [false, true]) {
  test(`mobile hides closed municipality from cached selectors (offline=${offline})`, async () => {
    const page = await mobile('', [], {offline, prefeituraId: 14, prefeituras: [
      {id: 14, nome: 'Prefeitura de Pesqueira'}, {id: 40, nome: 'Prefeitura de Arcoverde'}]});
    assert.doesNotMatch(page.app.innerHTML, /Pesqueira|value="14"/);
    assert.match(page.app.innerHTML, /Arcoverde/);
    assert.notEqual(JSON.parse(page.stored.get('prefeitura_id')), 14);
  });
}

for (const hash of ['', '#agente', '#agente/visita/0', '#caso-suspeito']) {
  test(`mobile retains citizen features and blocks retired hash ${hash || '(home)'}`, async () => {
    const page = await mobile(hash);
    for (const card of ['relatar-foco', 'alertas', 'chat']) assert.match(page.app.innerHTML, new RegExp(`data-card="${card}"`));
    assert.match(page.app.innerHTML, /\/portal-cidadao\/boletim-dengue/);
    assert.doesNotMatch(page.app.innerHTML, /data-card="(?:agente|caso-suspeito)"/);
    assert.ok(page.requests.every(call => !/\/agente|\/relato-saude|\/mobile\/me/.test(call.url)));
  });
}

test('offline queue sends citizen reports and preserves archived visits and health reports', async () => {
  const queued = ['foco', 'visita', 'caso'].map((kind, index) => ({
    id: String(index), kind, fields: {foco: 'Pneu'}, files: [],
    createdAt: '2026-11-18T12:00:00Z', protocolo: null, erro: null,
  }));
  const page = await mobile('#enviados', queued);
  assert.deepEqual(page.requests.filter(call => call.method === 'POST').map(call => call.url), ['/portal-cidadao/denuncias']);
  assert.equal(page.rows.find(row => row.kind === 'foco').protocolo, 'DEMO-001');
  for (const kind of ['visita', 'caso']) {
    assert.deepEqual(page.rows.find(row => row.kind === kind), queued.find(row => row.kind === kind));
  }
  assert.doesNotMatch(page.app.innerHTML, /Caso suspeito:|Visita: imóvel/);
});

const panel = '/api/mobile/agente/painel?demo=false', profile = '/api/mobile/me';
const reply = (status, data) => ({ok: status === 200, status, json: async () => data});
const agentCache = {agente_painel: {resumo_hoje: {visitas: 42}}, agente_me: {telegram: {vinculado: true}}};

test('agent refreshes the panel and profile using the active session', async () => {
  const page = await mobile('#agente', [], {
    vigilancia: true, respond: url => reply(200, url === panel ? agentCache.agente_painel : agentCache.agente_me),
  });
  assert.match(page.app.innerHTML, /Telegram vinculado/);
  assert.deepEqual(JSON.parse(page.stored.get('agente_painel')), agentCache.agente_painel);
  assert.deepEqual(JSON.parse(page.stored.get('agente_me')), agentCache.agente_me);
});

test('an explicit denial never falls back to a previously cached panel', async () => {
  const page = await mobile('#agente', [], {
    vigilancia: true, cache: agentCache, respond: () => reply(403, {error: 'Sem permissão.'}),
  });
  assert.match(page.toast.textContent, /Sem permissão/);
  assert.equal(page.stored.has('agente_painel'), false);
  assert.doesNotMatch(page.app.innerHTML, /Painel do agente/);
});

for (const denied of [panel, profile]) {
  test(`agent session ends on 401 from ${denied} and delayed GPS cannot restore the panel`, async () => {
    const calls = [];
    let locate;
    const page = await mobile('#agente', [], {
      vigilancia: true, cache: agentCache, geolocation: {getCurrentPosition: resolve => { locate = resolve; }},
      respond(url, headers) {
        calls.push([url, headers.Authorization]);
        return url === denied ? reply(401, {error: 'Faça login novamente.'}) : reply(200, {});
      },
    });
    assert.deepEqual(calls, (denied === panel ? [panel] : [panel, profile]).map(url => [url, 'Bearer cached-token']));
    assert.match(page.toast.textContent, /Faça login novamente/);
    for (const key of ['agente_token', 'agente_usuario', 'agente_painel', 'agente_me']) assert.equal(page.stored.has(key), false);
    locate({coords: {latitude: 1, longitude: 1}});
    await tick();
    assert.match(page.app.innerHTML, /Entre com seu usuário/);
    assert.doesNotMatch(page.app.innerHTML, /Painel do agente/);
  });
}

test('logging out with an outstanding panel request prevents a stale cache write or profile request', async () => {
  let finish;
  const page = await mobile('#agente', [], {vigilancia: true, respond: () => new Promise(resolve => { finish = resolve; })});
  page.buttons.get('#btnLogout')();
  finish(reply(200, agentCache.agente_painel));
  await tick();
  assert.equal(page.stored.has('agente_painel'), false);
  assert.ok(page.requests.every(call => call.url !== profile));
  assert.match(page.app.innerHTML, /Entre com seu usuário/);
});

test('offline agent can still use the last authorized panel without losing the session', async () => {
  const page = await mobile('#agente', [], {vigilancia: true, offline: true, cache: agentCache});
  assert.match(page.app.innerHTML, /Sem conexão: mostrando dados salvos/);
  assert.match(page.app.innerHTML, /Telegram vinculado/);
  assert.equal(JSON.parse(page.stored.get('agente_token')), 'cached-token');
  assert.deepEqual(JSON.parse(page.stored.get('agente_painel')), agentCache.agente_painel);
});

test('service worker displays public push and opens the notification destination', async () => {
  const handlers = {}, notifications = [], opened = [], pending = [];
  const worker = fs.readFileSync(path.join(__dirname, '../app/static/sw.js'), 'utf8');
  vm.runInNewContext(worker, {self: {
    addEventListener: (name, fn) => {handlers[name] = fn;},
    registration: {showNotification: async (title, options) => notifications.push({title, options})},
    clients: {matchAll: async () => [], openWindow: async url => opened.push(url)},
  }});
  handlers.push({data: {json: () => ({title: 'Aviso municipal', body: 'Confira as orientações no portal.'})},
    waitUntil: promise => pending.push(promise)});
  await Promise.all(pending);
  assert.equal(notifications[0].title, 'Aviso municipal');
  assert.equal(notifications[0].options.body, 'Confira as orientações no portal.');
  handlers.notificationclick({notification: {close() {}, data: {url: '/portal-cidadao/boletim-dengue'}},
    waitUntil: promise => pending.push(promise)});
  await Promise.all(pending);
  assert.deepEqual(opened, ['/portal-cidadao/boletim-dengue']);
});
