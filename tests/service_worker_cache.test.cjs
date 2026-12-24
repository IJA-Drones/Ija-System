const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('versioned Azul assets bypass an old unversioned cache and reuse their own cache', async () => {
  const handlers = {};
  const path = '/static/js/azul-tutorial-launcher.js';
  const entries = new Map([[path, {body: 'old'}]]);
  const key = request => typeof request === 'string' ? request : request.url;
  let fetches = 0;
  const cache = {
    match: async request => entries.get(key(request)),
    put: async (request, response) => entries.set(key(request), response),
  };
  vm.runInNewContext(fs.readFileSync('app/static/sw.js', 'utf8'), {
    self: {location: {origin: 'https://system.test'}, addEventListener: (type, handler) => {handlers[type] = handler;}},
    caches: {...cache, open: async () => cache}, URL,
    fetch: async () => {fetches++; return {ok: true, body: 'fixed', clone() {return this;}};},
  });
  const request = {method: 'GET', url: `https://system.test${path}?v=20261119-1`};
  let response;
  handlers.fetch({request, respondWith: promise => {response = promise;}});
  assert.equal((await response).body, 'fixed');
  await Promise.resolve();
  handlers.fetch({request, respondWith: promise => {response = promise;}});
  assert.equal((await response).body, 'fixed');
  assert.equal(fetches, 1);
  assert.equal(entries.get(path).body, 'old');
});

test('mobile offline page stays anonymous and Azul recordings bypass the service worker', async () => {
  const handlers = {}, origin = 'https://system.test';
  const fetches = [];
  let pending, installFiles, cacheReads = 0, writes = 0;
  const cache = {
    async addAll(files) { installFiles = files; },
    async put() { writes++; },
    async match() { cacheReads++; return {status: 200}; },
  };
  vm.runInNewContext(fs.readFileSync('app/static/sw.js', 'utf8'), {
    self: {location: {origin}, addEventListener(type, fn) {handlers[type] = fn;}, skipWaiting() {}},
    URL, Request: class extends Request { constructor(path, init) { super(new URL(path, origin), init); } },
    caches: {open: async () => cache, match: cache.match},
    fetch: async request => { fetches.push(request.url); return {status: 200}; },
  });
  handlers.install({waitUntil(task) { pending = task; }});
  await pending;
  const offlinePage = installFiles.find(file => file.url === origin + '/m/');
  assert.equal(offlinePage.credentials, 'omit');
  assert.ok(installFiles.every(file => !new URL(file.url || file, origin).pathname.startsWith('/static/audio/')));

  const mobileRequest = new Request(origin + '/m/');
  handlers.fetch({request: mobileRequest, respondWith(task) { pending = task; }});
  assert.equal((await pending).status, 200);

  const recordings = [
    '/static/audio/azul-falas/' + 'a'.repeat(64) + '.wav?v=123456789abc',
    '/static/audio/azul-inicio-chamada.wav',
    '/static/audio/azul-escopo-chamada.wav',
  ];
  for (const path of recordings) {
    for (const credentials of ['omit', 'same-origin']) {
      const request = new Request(origin + path, {credentials});
      handlers.fetch({request, respondWith() { assert.fail('The worker intercepted a protected recording'); }});
    }
  }
  assert.deepEqual(fetches, [mobileRequest.url]);
  assert.equal(cacheReads, 0);
  assert.equal(writes, 0);
});
