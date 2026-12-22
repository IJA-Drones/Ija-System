const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../app/static/js/dev-video-uploads.js'), 'utf8');
const template = fs.readFileSync(path.join(__dirname, '../app/templates/dev_video_uploads.html'), 'utf8');

class Element {
  constructor(tag = 'div', document) {
    this.tag = tag; this.children = []; this.style = {}; this.attributes = {};
    this.events = {}; this.value = ''; this.hidden = false; this._text = '';
    this.ownerDocument = document; this.parentElement = null;
    this.open = false; this.disabled = false; this.className = ''; this.dataset = {};
    this.classList = {contains: name => this.className.split(/\s+/).includes(name)};
  }
  set innerHTML(value) { throw new Error('Untrusted upload data must use textContent'); }
  set textContent(value) { this.replaceChildren(); this._text = String(value); }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(' '); }
  get firstElementChild() { return this.children[0] || null; }
  get nextElementSibling() {
    const siblings = this.parentElement?.children;
    return siblings?.[siblings.indexOf(this) + 1] || null;
  }
  insertBefore(child, before) {
    if (child === before) return child;
    if (child.tag === 'fragment') {
      for (const node of [...child.children]) this.insertBefore(node, before);
      return child;
    }
    child.remove();
    const index = before == null ? this.children.length : this.children.indexOf(before);
    assert.notEqual(index, -1, 'insertBefore reference must belong to the parent');
    this.children.splice(index, 0, child);
    child.parentElement = this;
    return child;
  }
  remove() {
    if (!this.parentElement) return;
    const siblings = this.parentElement.children;
    siblings.splice(siblings.indexOf(this), 1);
    this.parentElement = null;
  }
  appendChild(child) { return this.insertBefore(child, null); }
  append(...children) { children.forEach(child => this.appendChild(child)); }
  replaceChildren(...children) {
    for (const child of this.children) child.parentElement = null;
    this._text = ''; this.children = []; this.append(...children);
  }
  focus() { this.ownerDocument.activeElement = this; }
  scrollIntoView() { this.scrolledIntoView = true; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  getAttribute(key) { return this.attributes[key] ?? null; }
  removeAttribute(key) { delete this.attributes[key]; }
  addEventListener(name, callback) { this.events[name] = callback; }
  fire(name, event = {}) { return this.events[name]?.call(this, {target:this, currentTarget:this, ...event}); }
}

function browser(resume) {
  const document = new Element('document');
  document.body = new Element('body', document);
  document.activeElement = document.body;
  document.createElement = tag => new Element(tag, document);
  document.createDocumentFragment = () => new Element('fragment', document);
  const nodes = {};
  for (const [, id] of template.matchAll(/\bid="(videoUploadMonitor|monitor\w+)"/g)) {
    if (!resume && id.startsWith('monitorResume')) continue;
    nodes[id] = document.createElement('div');
    nodes[id].id = id;
  }
  // The template generates these counters and filter buttons in a Jinja loop.
  const metrics = {Waiting:'waiting', Inactive:'inactive', Errors:'error', Cancelled:'cancelled', Success:'success'};
  for (const key of Object.keys(metrics)) nodes['monitor' + key] = document.createElement('strong');
  const filters = ['occupied', ...Object.values(metrics)].map(value => {
    const button = document.createElement('button');
    button.dataset.monitorFilter = value;
    button.setAttribute('data-monitor-filter', value);
    return button;
  });
  nodes.videoUploadMonitor.dataset = {
    url: '/dev/envios-videos/data', stopUrl: '/dev/envios-videos/SESSION_ID/interromper', videoUrl: '/os/OS_ID/video',
  };
  nodes.monitorStopStatus.hidden = true;
  nodes.monitorFilter.value = 'all';
  document.getElementById = id => nodes[id] || null;
  document.querySelector = selector => selector === 'meta[name="csrf-token"]' ? {content:'test-csrf'} : null;
  document.querySelectorAll = selector => selector === '[data-monitor-filter]' ? filters : [];
  const window = new Element('window');
  if (resume) {
    const submit = document.createElement('button');
    nodes.monitorResume.querySelector = () => submit;
    nodes.monitorResume.hidden = true;
    nodes.videoUploadMonitor.dataset.resumeUrl = '/dev/envios-videos/SESSION_ID/retomar';
    window.SystemVideoQueue = {resume};
  }
  const requests = [], timers = new Map();
  let timerId = 0;
  vm.runInNewContext(source, {
    document, window, Intl, Date, AbortController,
    setTimeout(callback, delay) { timers.set(++timerId, {callback, delay}); return timerId; },
    clearTimeout(id) { timers.delete(id); },
    fetch(url, options) {
      return new Promise((resolve, reject) => requests.push({url, options, resolve, reject}));
    }
  });
  const flush = () => new Promise(resolve => setImmediate(resolve));
  return {nodes, document, window, requests, timers, flush,
    async reply(index, data, overrides = {}) {
      requests[index].resolve({ok: true, redirected: false, json: async () => data, ...overrides});
      await flush();
    }};
}

function item(sequence, overrides = {}) {
  return {id: String(sequence), sequence, sender_name: 'Conta ' + sequence, sender_pilot: 'Piloto ' + sequence,
    os_id: sequence, os_pilot: null, team_name: 'Equipe teste', municipality: 'Município teste',
    file_name: 'vídeo-' + sequence + '.mp4', status: 'active', queue_state: 'active', progress: 25,
    progress_label: 'Recebimento no servidor', total_bytes: 1048576, received_bytes: 262144,
    last_activity: 1796810400, message: 'Recebendo vídeo', ...overrides};
}

function payload(items = [item(1)]) {
  return {items, counts: {active: 4, waiting: 2, inactive: 0, errors: 1, success: 1, cancelled: 1},
    max_active: 4, generated_at: 1796810400};
}

function findElement(root, matches) {
  if (matches(root)) return root;
  for (const child of root.children) {
    const match = findElement(child, matches);
    if (match) return match;
  }
}

function records(b) {
  return [...b.nodes.monitorPending.children, ...b.nodes.monitorRows.children];
}

function orderNumber(row) {
  assert.equal(row.tag, 'details');
  const summary = findElement(row, node => node.tag === 'summary');
  assert(summary, 'Each upload must provide a summary');
  const order = summary.textContent.match(/OS\s+(\d+)/);
  assert(order, 'Upload summary should identify its OS');
  return Number(order[1]);
}

function upload(b, number) {
  const row = records(b).find(row => orderNumber(row) === number);
  assert(row, 'Expected an upload for OS ' + number);
  return row;
}

function field(row, name) {
  const element = findElement(row, node => node.classList.contains('vm-' + name));
  assert(element, 'Missing upload field ' + name);
  return element.textContent;
}

function button(row, label) {
  return findElement(row, node => node.tag === 'button' && node.textContent.startsWith(label));
}

function stopButton(row) {
  return button(row, 'Interromp');
}

test('only pending uploads offer a stop action, including stale uploads at each stage', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1), item(2, {status:'waiting', queue_state:'waiting'}),
    item(3, {status:'processing', queue_state:'processing'}), item(4, {status:'stalled'}),
    item(5, {status:'inactive', queue_state:'waiting'}), item(6, {status:'inactive', queue_state:'active'}),
    item(7, {status:'inactive', queue_state:'processing'}),
    item(8, {status:'cancelled', queue_state:'cancelled', duration_seconds:15, duration_scope:'queue'}),
    item(9, {status:'error', queue_state:'error'}), item(10, {status:'success', queue_state:'success'}),
    item(11, {status:'cancelling', queue_state:'cancelling'})
  ]));
  for (const id of [1, 2, 3, 4, 5, 6, 7]) assert.equal(stopButton(upload(b, id)).textContent, 'Interromper envio');
  for (const id of [8, 9, 10, 11]) assert(!stopButton(upload(b, id)));
  assert.match(upload(b, 3).textContent, /Processando/);
  assert.match(upload(b, 11).textContent, /Interrompendo/);
  assert.equal(b.nodes.monitorCancelled.textContent, '1');
  b.nodes.monitorFilter.value = 'cancelled';
  b.nodes.monitorFilter.fire('change');
  assert.deepEqual(records(b).map(orderNumber), [8]);
  assert.match(upload(b, 8).textContent, /Interrompido/);
  assert.match(field(upload(b, 8), 'duration'), /15 s.*Até a interrupção/);
  b.nodes.monitorFilter.value = 'cancelling';
  b.nodes.monitorFilter.fire('change');
  assert.deepEqual(records(b).map(orderNumber), [11]);
  assert.match(upload(b, 11).textContent, /Interrompendo/);
});

test('confirmation identifies the file and order; declining sends nothing', async () => {
  const b = browser();
  const file = '<b>original</b>.mp4';
  await b.reply(0, payload([item(9125, {status:'inactive', queue_state:'processing', file_name:file,
    progress:77, received_bytes:1048576})]));
  let prompt;
  b.window.Swal = {fire: async options => { prompt = options; return {isConfirmed:false}; }};
  const stop = stopButton(upload(b, 9125));
  assert.equal(stop.attributes['aria-label'], 'Interromper envio da OS 9125');
  await stop.fire('click');
  assert.match(prompt.titleText, /OS 9125/);
  assert(prompt.text.includes(file));
  assert.match(prompt.text, /não será retomado automaticamente/);
  assert.equal(prompt.html, undefined);
  assert.equal(prompt.focusCancel, true);
  assert.equal(b.requests.length, 1);
  assert.equal(b.nodes.monitorStopStatus.hidden, true);
  assert.equal(stopButton(upload(b, 9125)).disabled, false);
});

test('inactive processing warns about stopping a fully received file in the details', async () => {
  const b = browser(async () => assert.fail('A processing job cannot be resumed from the browser'));
  await b.reply(0, payload([
    item(1, {status:'inactive', queue_state:'processing', stale:true, progress:77,
      received_bytes:1048576, progress_label:'Processamento e envio ao Skybox'}),
    item(2, {status:'inactive', queue_state:'active', stale:true}),
  ]));
  const processing = upload(b, 1);
  processing.open = true;
  const details = processing.children.filter(child => child.tag !== 'summary');
  assert(details.some(detail => /antes de interromper/i.test(detail.textContent)));
  assert(stopButton(processing));
  assert(!button(processing, 'Retomar'));
  assert(button(upload(b, 2), 'Retomar'));
  assert.doesNotMatch(upload(b, 2).textContent, /antes de interromper/i);
});

test('the confirmed stop targets one session, blocks duplicates across polls and tracks deferred cancellation', async () => {
  const b = browser();
  const task = item(9125, {id:'abc123', status:'inactive', queue_state:'processing', progress:94});
  const stale = payload([task, item(9200)]);
  await b.reply(0, stale);
  b.window.confirm = text => text.includes('OS 9125') && text.includes(task.file_name);
  const stop = stopButton(upload(b, 9125));
  b.nodes.monitorRefresh.fire('click');
  const request = stop.fire('click');
  stop.fire('click');
  assert.equal(b.requests.length, 3);
  const {url, options} = b.requests[2];
  assert.equal(url, '/dev/envios-videos/abc123/interromper');
  assert.equal(options.method, 'POST');
  assert.equal(options.credentials, 'same-origin');
  assert.equal(options.mode, 'same-origin');
  assert.equal(options.headers['X-CSRFToken'], 'test-csrf');
  await b.reply(2, {success:true, status:'cancelling'}, {status:202});
  await request;
  await b.reply(1, stale);
  assert.equal(stopButton(upload(b, 9125)).disabled, true);
  assert.equal(stopButton(upload(b, 9200)).disabled, false);
  assert.match(b.nodes.monitorStopStatus.textContent, /OS 9125.*Interrupção solicitada/);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(3, payload([{...task, status:'cancelling', queue_state:'cancelling'}]));
  assert.match(upload(b, 9125).textContent, /Interrompendo/);
  assert(!stopButton(upload(b, 9125)));
  b.nodes.monitorRefresh.fire('click');
  await b.reply(4, payload([{...task, status:'cancelled', queue_state:'cancelled'}]));
  assert.match(b.nodes.monitorStopStatus.textContent, /OS 9125.*Envio interrompido/);
  assert(!stopButton(upload(b, 9125)));
  assert.equal(b.requests.filter(r => r.options.method === 'POST').length, 1);
});

test('stopping a paused upload closes its resume form and hides both actions immediately', async () => {
  const b = browser(async () => assert.fail('A stopped upload cannot resume'));
  await b.reply(0, payload([item(1, {status:'inactive', queue_state:'waiting'})]));
  b.window.confirm = () => true;
  const row = upload(b, 1);
  button(row, 'Retomar').fire('click');
  assert.equal(b.nodes.monitorResume.hidden, false);
  stopButton(row).fire('click');
  assert.equal(b.nodes.monitorResume.hidden, true);
  assert.doesNotMatch(upload(b, 1).textContent, /Retomar|Interromper envio/);
  await b.reply(1, {success:true, status:'cancelled'});
  assert.match(b.nodes.monitorStopStatus.textContent, /Envio interrompido/);
  assert.equal(b.requests[2].options.method, 'GET');
  await b.reply(2, payload([item(1, {status:'cancelled', queue_state:'cancelled'})]));
  assert(!button(upload(b, 1), ''));
});

test('failed stops show safe, persistent feedback and never fabricate a successful cancellation', async () => {
  const b = browser();
  await b.reply(0, payload());
  b.window.confirm = () => true;
  stopButton(upload(b, 1)).fire('click');
  await b.reply(1, {error:'<b>Operação em andamento.</b>'}, {ok:false, status:409});
  await b.reply(2, payload());
  assert.equal(b.nodes.monitorStopStatus.hidden, false);
  assert.match(b.nodes.monitorStopStatus.textContent, /<b>Operação em andamento\.<\/b>/);
  const again = stopButton(upload(b, 1));
  assert.equal(again.disabled, false);
  again.fire('click');
  b.requests[3].reject(new Error('offline'));
  await b.flush();
  assert.match(b.nodes.monitorStopStatus.textContent, /Não foi possível confirmar/);
  await b.reply(4, payload());
  stopButton(upload(b, 1)).fire('click');
  await b.reply(5, {}, {redirected:true});
  assert.match(b.nodes.monitorStopStatus.textContent, /sessão expirou/);
});

test('renders global queue in order, stage progress, pilot identities and literal error text safely', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(6, {status: 'waiting', queue_state: 'waiting', queue_position: 2}),
    item(8, {status: 'error', queue_state: 'error', error: '<img src=x onerror=alert(1)>'}),
    item(1), item(5, {status: 'waiting', queue_state: 'waiting', queue_position: 1, received_bytes: 0}),
    item(7, {status: 'success', queue_state: 'success', progress: 100})
  ]));
  assert.deepEqual(b.nodes.monitorPending.children.map(orderNumber), [1, 5, 6]);
  assert.deepEqual(b.nodes.monitorRows.children.map(orderNumber), [8, 7]);
  assert.match(upload(b, 5).textContent, /Posição 1 da fila/);
  assert.match(upload(b, 5).textContent, /0 MB de 1 MB recebidos/);
  assert.match(upload(b, 6).textContent, /Posição 2 da fila/);
  assert.match(upload(b, 8).textContent, /<img src=x onerror=alert\(1\)>/);
  const active = upload(b, 1);
  const facts = field(active, 'facts');
  assert.match(facts, /Piloto 1/);
  assert.match(facts, /Conta de envio · Conta 1/);
  const progress = findElement(active, node => node.attributes.role === 'progressbar');
  assert.equal(progress.attributes['aria-valuenow'], '25');
  assert.equal(b.nodes.monitorActive.textContent, '4 / 4');
  assert.equal(b.nodes.monitorFailure.hidden, true);
  assert.equal(b.nodes.monitorRefresh.disabled, false);
  assert([...b.timers.values()].some(timer => timer.delay === 5000));
});

test('only successful uploads link to the current video for the corresponding OS', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1), item(2, {status:'error', queue_state:'error'}),
    item(3, {os_id:9125, status:'success', queue_state:'success', media_url:'https://example.invalid/not-trusted'}),
    item(4, {status:'cancelled', queue_state:'cancelled'}),
  ]));
  const link = row => findElement(row, node => node.tag === 'a' && /vídeo atual da OS/i.test(node.textContent));
  for (const id of [1, 2, 4]) assert(!link(upload(b, id)));
  const current = link(upload(b, 9125));
  assert.equal(current.href, '/os/9125/video');
  assert.equal(current.target, '_blank');
  assert.match(current.rel, /\bnoopener\b/);
});

test('refresh never overlaps requests and makes only observational GETs', async () => {
  const b = browser();
  b.nodes.monitorRefresh.fire('click'); b.nodes.monitorRefresh.fire('click');
  assert.equal(b.requests.length, 1);
  await b.reply(0, payload());
  b.nodes.monitorRefresh.fire('click');
  assert.equal(b.requests.length, 2);
  await b.reply(1, payload());
  for (const request of b.requests) {
    assert.equal(request.url, '/dev/envios-videos/data');
    assert.equal(request.options.method, 'GET');
    assert.equal(request.options.cache, 'no-store');
    assert.equal(request.options.credentials, 'same-origin');
  }
});

test('refresh keeps details open and control focus on the same upload while updating progress', async () => {
  const b = browser();
  await b.reply(0, payload([item(1), item(2)]));
  upload(b, 2).open = true;
  stopButton(upload(b, 2)).focus();
  const poll = [...b.timers.values()].find(timer => timer.delay === 5000);
  poll.callback();
  await b.reply(1, payload([item(2, {progress:80}), item(3)]));
  const updated = upload(b, 2);
  assert.equal(updated.open, true);
  assert.equal(b.document.activeElement, stopButton(updated));
  assert.equal(upload(b, 3).open, false);
  const progress = findElement(updated, node => node.attributes.role === 'progressbar');
  assert.equal(progress.getAttribute('aria-valuenow'), '80');
  updated.open = false;
  b.nodes.monitorRefresh.fire('click');
  await b.reply(2, payload([item(2, {progress:90}), item(3)]));
  assert.equal(upload(b, 2).open, false);
});

test('history pages hold ten completed uploads and leave pending uploads visible', async () => {
  const b = browser();
  const history = Array.from({length:12}, (_, i) => item(i + 1, {
    status:'success', queue_state:'success', progress:100, last_activity:1796810400 + i
  }));
  await b.reply(0, payload([...history, item(13)]));
  const {monitorPending, monitorRows, monitorNext, monitorPrev, monitorPages} = b.nodes;
  const firstPage = [12, 11, 10, 9, 8, 7, 6, 5, 4, 3];
  assert.equal(monitorPages.hidden, false);
  assert.equal(monitorPrev.disabled, true);
  assert.equal(monitorNext.disabled, false);
  assert.deepEqual(monitorRows.children.map(orderNumber), firstPage);
  monitorNext.fire('click');
  assert.equal(b.nodes.monitorHistory.scrolledIntoView, true);
  assert.deepEqual(monitorRows.children.map(orderNumber), [2, 1]);
  assert.deepEqual(monitorPending.children.map(orderNumber), [13]);
  assert.equal(monitorNext.disabled, true);
  assert.equal(monitorPrev.disabled, false);
  monitorPrev.fire('click');
  assert.deepEqual(monitorRows.children.map(orderNumber), firstPage);
  assert.equal(b.requests.length, 1);
});

test('start time is displayed in Brasilia time and remains stable across progress refreshes', async () => {
  const b = browser();
  const started_at = Date.UTC(2026, 11, 9, 13, 40, 10) / 1000;
  await b.reply(0, payload([item(1, {started_at, start_label: 'Entrada na fila'})]));
  const startText = field(upload(b, 1), 'start');
  assert.match(startText, /09\/12, 10:40:10.*Entrada na fila/);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, payload([item(1, {started_at, start_label: 'Entrada na fila', progress: 80, last_activity: started_at + 90})]));
  const row = upload(b, 1);
  assert.equal(field(row, 'start'), startText);
  assert.match(field(row, 'activity'), /10:41:40/);
});

test('duration advances during upload and shows a fixed total after success', async () => {
  const b = browser();
  await b.reply(0, payload([item(1, {duration_seconds: 65, duration_scope: 'queue'})]));
  assert.match(field(upload(b, 1), 'duration'), /1 min 5 s.*Tempo decorrido.*Inclui espera na fila/);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, payload([item(1, {duration_seconds: 125, duration_scope: 'queue'})]));
  assert.match(field(upload(b, 1), 'duration'), /2 min 5 s/);
  const done = item(1, {status: 'success', queue_state: 'success', duration_seconds: 142, duration_scope: 'queue'});
  b.nodes.monitorRefresh.fire('click'); await b.reply(2, payload([done]));
  const total = field(upload(b, 1), 'duration');
  assert.match(total, /2 min 22 s.*Tempo total/);
  b.nodes.monitorRefresh.fire('click'); await b.reply(3, {...payload([done]), generated_at: 1796814000});
  assert.equal(field(upload(b, 1), 'duration'), total);
});

test('duration handles hours, zero, old processing records, errors and missing timestamps explicitly', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1, {duration_seconds: 3723, duration_scope: 'queue'}),
    item(2, {duration_seconds: 0, duration_scope: 'queue'}),
    item(3, {status: 'success', queue_state: 'success', duration_seconds: 90, duration_scope: 'processing'}),
    item(4, {status: 'error', queue_state: 'error', duration_seconds: 42, duration_scope: 'queue'}),
    item(5, {duration_seconds: null})
  ]));
  assert.match(field(upload(b, 1), 'duration'), /1 h 2 min 3 s/);
  assert.match(field(upload(b, 2), 'duration'), /(?:^|\D)0 s/);
  assert.match(field(upload(b, 5), 'duration'), /Duração indisponível/);
  assert.match(field(upload(b, 4), 'duration'), /42 s.*Até o último registro/);
  assert.match(field(upload(b, 3), 'duration'), /1 min 30 s.*Total do processamento.*Desde o processamento/);
});

test('a paused upload shows duration up to its last activity', async () => {
  const b = browser();
  await b.reply(0, payload([item(1, {status:'inactive', queue_state:'waiting', duration_seconds:684, duration_scope:'queue'})]));
  const row = upload(b, 1);
  assert.match(row.textContent, /Sem atualização/);
  assert.match(field(row, 'duration'), /11 min 24 s.*Até a última atividade/);
});

test('the time without a signal comes from the server clock and distinguishes stalled chunks', async () => {
  const b = browser();
  const now = 1796810400;
  await b.reply(0, payload([
    item(1, {status:'inactive', queue_state:'processing', last_activity:now - 10560}),
    item(2, {status:'stalled', last_activity:now, last_part_at:now - 121}),
    item(3, {last_activity:now - 8})
  ]));
  assert.match(field(upload(b, 1), 'signal'), /Sem sinal há 2 h 56 min/);
  assert.match(field(upload(b, 2), 'signal'), /Última parte há 2 min/);
  assert.match(field(upload(b, 3), 'signal'), /Sinal agora/);
});

test('the occupied slots filter includes inactive processing but excludes waiting uploads', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1), item(2, {status:'inactive', queue_state:'processing'}),
    item(3, {status:'waiting', queue_state:'waiting'}),
    item(4, {status:'inactive', queue_state:'waiting'}),
    item(5, {status:'cancelling', queue_state:'cancelling'}),
  ]));
  const capacity = b.document.querySelectorAll('[data-monitor-filter]').find(node => node.dataset.monitorFilter === 'occupied');
  capacity.fire('click');
  assert.deepEqual(records(b).map(orderNumber), [1, 2, 5]);
  capacity.fire('click');
  assert.equal(records(b).length, 5);
});

test('the Dev panel attaches the chosen original to the selected paused session', async () => {
  const calls = [];
  const b = browser(async (file, url) => calls.push({file, url}));
  await b.reply(0, payload([
    item(1, {status:'inactive', queue_state:'waiting'}),
    item(2, {status:'success', queue_state:'success'}),
  ]));
  const resume = button(upload(b, 1), 'Retomar');
  assert.equal(resume.textContent, 'Retomar com o arquivo original');
  assert(!button(upload(b, 2), ''));
  resume.fire('click');
  assert.equal(b.nodes.monitorResume.hidden, false);
  const file = {name:'original.mp4'};
  b.nodes.monitorResumeFile.files = [file];
  await b.nodes.monitorResume.fire('submit', {preventDefault() {}});
  assert.deepEqual(calls, [{file, url:'/dev/envios-videos/1/retomar'}]);
  assert.equal(b.nodes.monitorResumeStatus.textContent, 'Retomada incluída na sua fila de vídeos.');
});

test('a connected upload with no new parts stays discoverable among ongoing uploads', async () => {
  const b = browser();
  await b.reply(0, payload([item(1, {status:'stalled', last_part_at:1796810100})]));
  b.nodes.monitorFilter.value = 'ongoing';
  b.nodes.monitorFilter.fire('change');
  const row = upload(b, 1);
  assert.match(row.textContent, /Sem partes novas/);
  assert.match(field(row, 'activity'), /Último sinal.*Última parte confirmada em/);
});

test('legacy and missing start dates are labelled without breaking existing rows', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1, {started_at: 1796810400, start_label: 'Início do processamento'}),
    item(2, {started_at: null}), item(3), item(4, {started_at: 1e100})
  ]));
  assert.equal(records(b).length, 4);
  assert.match(field(upload(b, 1), 'start'), /Início do processamento/);
  for (const id of [2, 3, 4]) assert.match(field(upload(b, id), 'start'), /—\s*Horário não registrado/);
  assert.equal(b.nodes.monitorFailure.hidden, true);
});

test('failed refresh preserves last confirmed rows and automatically schedules recovery', async () => {
  const b = browser(); await b.reply(0, payload());
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, {}, {ok: false, status: 503});
  assert.equal(records(b).length, 1);
  assert.match(upload(b, 1).textContent, /Piloto 1/);
  assert.equal(b.nodes.monitorFailure.hidden, false);
  assert.match(b.nodes.monitorFailure.textContent, /última consulta/);
  const retry = [...b.timers.values()].find(timer => timer.delay === 5000);
  retry.callback();
  await b.reply(2, payload([item(2)]));
  assert.match(upload(b, 2).textContent, /Piloto 2/);
  assert.equal(b.nodes.monitorFailure.hidden, true);
});

test('search and status filters remain usable while a refresh is pending', async () => {
  const b = browser();
  await b.reply(0, payload([item(1), item(2, {status: 'waiting', queue_state: 'waiting', queue_position: 1})]));
  b.nodes.monitorRefresh.fire('click');
  b.nodes.monitorSearch.value = 'piloto 2'; b.nodes.monitorSearch.fire('input');
  assert.deepEqual(records(b).map(orderNumber), [2]);
  b.nodes.monitorFilter.value = 'error'; b.nodes.monitorFilter.fire('change');
  assert.equal(records(b).length, 0);
  assert.equal(b.nodes.monitorEmpty.hidden, false);
});

test('OS search and the attention filter combine across pending uploads and history', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1), item(2, {status:'inactive', queue_state:'processing'}),
    item(3, {status:'stalled'}), item(4, {status:'error', queue_state:'error'}),
    item(5, {status:'cancelled', queue_state:'cancelled'}),
    item(6, {status:'success', queue_state:'success'}),
    item(7, {status:'waiting', queue_state:'waiting'}),
  ]));
  const {monitorSearch, monitorFilter, monitorClear} = b.nodes;
  monitorSearch.value = 'OS 2';
  monitorSearch.fire('input');
  assert.deepEqual(records(b).map(orderNumber), [2]);
  monitorFilter.value = 'attention';
  monitorFilter.fire('change');
  assert.deepEqual(records(b).map(orderNumber), [2]);
  monitorSearch.value = '';
  monitorSearch.fire('input');
  assert.deepEqual(records(b).map(orderNumber), [2, 3, 4]);
  monitorClear.fire('click');
  assert.equal(monitorFilter.value, 'all');
  assert.equal(records(b).length, 7);
  const errors = b.document.querySelectorAll('[data-monitor-filter]').find(node => node.dataset.monitorFilter === 'error');
  errors.fire('click');
  assert.equal(errors.getAttribute('aria-pressed'), 'true');
  assert.deepEqual(records(b).map(orderNumber), [4]);
  assert.equal(b.requests.length, 1);
});

test('hidden pages stop polling, visible pages resume, leaving cancels pending observation', async () => {
  const b = browser(); await b.reply(0, payload());
  b.document.hidden = true; b.document.fire('visibilitychange');
  assert.equal(b.timers.size, 0);
  b.document.hidden = false; b.document.fire('visibilitychange');
  assert.equal(b.requests.length, 2);
  b.window.fire('pagehide');
  assert.equal(b.requests[1].options.signal.aborted, true);
  b.requests[1].reject(new Error('Aborted')); await b.flush();
  assert.equal(b.timers.size, 0);
  assert.equal(b.nodes.monitorFailure.hidden, true);
  b.window.fire('pageshow', {persisted: true});
  assert.equal(b.requests.length, 3);
});

test('expired sessions and invalid payloads cannot replace the last successful snapshot', async () => {
  const b = browser(); await b.reply(0, payload());
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, payload([]), {redirected: true});
  assert.deepEqual(records(b).map(orderNumber), [1]);
  assert.equal(b.nodes.monitorFailure.hidden, false);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(2, {items: null});
  assert.deepEqual(records(b).map(orderNumber), [1]);
});
