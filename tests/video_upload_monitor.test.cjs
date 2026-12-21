const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../app/static/js/dev-video-uploads.js'), 'utf8');

class Element {
  constructor(tag = 'div') {
    this.tag = tag; this.children = []; this.style = {}; this.attributes = {};
    this.events = {}; this.value = ''; this.hidden = false; this._text = '';
  }
  set innerHTML(value) { throw new Error('Untrusted upload data must use textContent'); }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(' '); }
  appendChild(child) {
    if (child.tag === 'fragment') this.children.push(...child.children);
    else this.children.push(child);
    return child;
  }
  replaceChildren(...children) { this._text = ''; this.children = []; children.forEach(child => this.appendChild(child)); }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener(name, callback) { this.events[name] = callback; }
  fire(name, event = {}) { return this.events[name]?.(event); }
}

function browser(resume) {
  const nodes = {};
  for (const id of ['videoUploadMonitor', 'monitorRows', 'monitorEmpty', 'monitorUpdated', 'monitorFailure',
    'monitorRefresh', 'monitorSearch', 'monitorFilter', 'monitorActive', 'monitorWaiting', 'monitorInactive', 'monitorErrors',
    'monitorSuccess', 'monitorCancelled', 'monitorStopStatus']) {
    nodes[id] = new Element();
  }
  nodes.videoUploadMonitor.dataset = {url: '/dev/envios-videos/data', stopUrl: '/dev/envios-videos/SESSION_ID/interromper'};
  nodes.monitorStopStatus.hidden = true;
  nodes.monitorFilter.value = 'all';
  const document = new Element('document'); document.hidden = false;
  document.body = {classList: {contains: () => false}};
  document.getElementById = id => nodes[id];
  document.querySelector = selector => selector === 'meta[name="csrf-token"]' ? {content:'test-csrf'} : null;
  document.createElement = tag => new Element(tag);
  document.createDocumentFragment = () => new Element('fragment');
  const window = new Element('window');
  if (resume) {
    for (const id of ['monitorResume', 'monitorResumeFile', 'monitorResumeTitle', 'monitorResumeStatus', 'monitorResumeClose']) {
      nodes[id] = new Element();
    }
    const submit = new Element('button');
    nodes.monitorResume.querySelector = () => submit;
    nodes.monitorResume.hidden = true;
    nodes.monitorResumeFile.focus = () => {};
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

function stopButton(row) {
  return row.children[3].children.find(child => child.tag === 'button' && child.textContent.startsWith('Interromp'));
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
  const rows = b.nodes.monitorRows.children;
  assert(rows.slice(0, 7).every(row => stopButton(row)?.textContent === 'Interromper envio'));
  assert(rows.slice(7).every(row => !stopButton(row)));
  assert.match(rows[7].textContent, /OS 11.*Interrompendo/);
  assert.equal(b.nodes.monitorCancelled.textContent, '1');
  b.nodes.monitorFilter.value = 'cancelled';
  b.nodes.monitorFilter.fire('change');
  assert.equal(b.nodes.monitorRows.children.length, 1);
  assert.match(b.nodes.monitorRows.textContent, /OS 8.*Interrompido.*15 s.*Até a interrupção/);
  b.nodes.monitorFilter.value = 'cancelling';
  b.nodes.monitorFilter.fire('change');
  assert.equal(b.nodes.monitorRows.children.length, 1);
  assert.match(b.nodes.monitorRows.textContent, /OS 11.*Interrompendo/);
});

test('confirmation identifies the file and order; declining sends nothing', async () => {
  const b = browser();
  const file = '<b>original</b>.mp4';
  await b.reply(0, payload([item(9125, {status:'inactive', queue_state:'processing', file_name:file})]));
  let prompt;
  b.window.Swal = {fire: async options => { prompt = options; return {isConfirmed:false}; }};
  const stop = stopButton(b.nodes.monitorRows.children[0]);
  assert.equal(stop.attributes['aria-label'], 'Interromper envio da OS 9125');
  await stop.fire('click');
  assert.match(prompt.titleText, /OS 9125/);
  assert(prompt.text.includes(file));
  assert.match(prompt.text, /não será retomado automaticamente/);
  assert.equal(prompt.html, undefined);
  assert.equal(prompt.focusCancel, true);
  assert.equal(b.requests.length, 1);
  assert.equal(b.nodes.monitorStopStatus.hidden, true);
  assert.equal(stopButton(b.nodes.monitorRows.children[0]).disabled, false);
});

test('the confirmed stop targets one session, blocks duplicates across polls and tracks deferred cancellation', async () => {
  const b = browser();
  const task = item(9125, {id:'abc123', status:'inactive', queue_state:'processing', progress:94});
  const stale = payload([task, item(9200)]);
  await b.reply(0, stale);
  b.window.confirm = text => text.includes('OS 9125') && text.includes(task.file_name);
  const stop = stopButton(b.nodes.monitorRows.children[0]);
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
  assert.equal(stopButton(b.nodes.monitorRows.children[0]).disabled, true);
  assert.equal(stopButton(b.nodes.monitorRows.children[1]).disabled, false);
  assert.match(b.nodes.monitorStopStatus.textContent, /OS 9125.*Interrupção solicitada/);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(3, payload([{...task, status:'cancelling', queue_state:'cancelling'}]));
  assert.match(b.nodes.monitorRows.textContent, /Interrompendo/);
  assert(!stopButton(b.nodes.monitorRows.children[0]));
  b.nodes.monitorRefresh.fire('click');
  await b.reply(4, payload([{...task, status:'cancelled', queue_state:'cancelled'}]));
  assert.match(b.nodes.monitorStopStatus.textContent, /OS 9125.*Envio interrompido/);
  assert(!stopButton(b.nodes.monitorRows.children[0]));
  assert.equal(b.requests.filter(r => r.options.method === 'POST').length, 1);
});

test('stopping a paused upload closes its resume form and hides both actions immediately', async () => {
  const b = browser(async () => assert.fail('A stopped upload cannot resume'));
  await b.reply(0, payload([item(1, {status:'inactive', queue_state:'waiting'})]));
  b.window.confirm = () => true;
  const row = b.nodes.monitorRows.children[0];
  row.children[3].children.find(child => child.textContent.startsWith('Retomar')).fire('click');
  assert.equal(b.nodes.monitorResume.hidden, false);
  stopButton(row).fire('click');
  assert.equal(b.nodes.monitorResume.hidden, true);
  assert.doesNotMatch(b.nodes.monitorRows.textContent, /Retomar|Interromper envio/);
  await b.reply(1, {success:true, status:'cancelled'});
  assert.match(b.nodes.monitorStopStatus.textContent, /Envio interrompido/);
  assert.equal(b.requests[2].options.method, 'GET');
  await b.reply(2, payload([item(1, {status:'cancelled', queue_state:'cancelled'})]));
  assert(!b.nodes.monitorRows.children[0].children[3].children.some(child => child.tag === 'button'));
});

test('failed stops show safe, persistent feedback and never fabricate a successful cancellation', async () => {
  const b = browser();
  await b.reply(0, payload());
  b.window.confirm = () => true;
  stopButton(b.nodes.monitorRows.children[0]).fire('click');
  await b.reply(1, {error:'<b>Operação em andamento.</b>'}, {ok:false, status:409});
  await b.reply(2, payload());
  assert.equal(b.nodes.monitorStopStatus.hidden, false);
  assert.match(b.nodes.monitorStopStatus.textContent, /<b>Operação em andamento\.<\/b>/);
  const again = stopButton(b.nodes.monitorRows.children[0]);
  assert.equal(again.disabled, false);
  again.fire('click');
  b.requests[3].reject(new Error('offline'));
  await b.flush();
  assert.match(b.nodes.monitorStopStatus.textContent, /Não foi possível confirmar/);
  await b.reply(4, payload());
  stopButton(b.nodes.monitorRows.children[0]).fire('click');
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
  const rows = b.nodes.monitorRows.children;
  assert.equal(rows.length, 5);
  assert.match(rows[0].textContent, /OS 1/);
  assert.match(rows[1].textContent, /OS 5.*Posição 1 da fila/);
  assert.match(rows[1].textContent, /0 MB de 1 MB recebidos/);
  assert.match(rows[2].textContent, /OS 6.*Posição 2 da fila/);
  assert.match(rows[3].textContent, /<img src=x onerror=alert\(1\)>/);
  assert.match(rows[0].textContent, /Piloto 1.*Conta: Conta 1/);
  const progress = rows[0].children[4].children.find(child => child.attributes.role === 'progressbar');
  assert.equal(progress.attributes['aria-valuenow'], '25');
  assert.equal(b.nodes.monitorActive.textContent, '4 / 4');
  assert.equal(b.nodes.monitorFailure.hidden, true);
  assert.equal(b.nodes.monitorRefresh.disabled, false);
  assert([...b.timers.values()].some(timer => timer.delay === 5000));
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

test('start time is displayed in Brasilia time and remains stable across progress refreshes', async () => {
  const b = browser();
  const started_at = Date.UTC(2026, 11, 9, 13, 40, 10) / 1000;
  await b.reply(0, payload([item(1, {started_at, start_label: 'Entrada na fila'})]));
  const startText = b.nodes.monitorRows.children[0].children[5].textContent;
  assert.match(startText, /09\/12, 10:40:10.*Entrada na fila/);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, payload([item(1, {started_at, start_label: 'Entrada na fila', progress: 80, last_activity: started_at + 90})]));
  const row = b.nodes.monitorRows.children[0];
  assert.equal(row.children[5].textContent, startText);
  assert.match(row.children[7].textContent, /10:41:40/);
});

test('duration advances during upload and shows a fixed total after success', async () => {
  const b = browser();
  await b.reply(0, payload([item(1, {duration_seconds: 65, duration_scope: 'queue'})]));
  assert.match(b.nodes.monitorRows.children[0].children[6].textContent, /1 min 5 s.*Tempo decorrido.*Inclui espera na fila/);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, payload([item(1, {duration_seconds: 125, duration_scope: 'queue'})]));
  assert.match(b.nodes.monitorRows.children[0].children[6].textContent, /2 min 5 s/);
  const done = item(1, {status: 'success', queue_state: 'success', duration_seconds: 142, duration_scope: 'queue'});
  b.nodes.monitorRefresh.fire('click'); await b.reply(2, payload([done]));
  const total = b.nodes.monitorRows.children[0].children[6].textContent;
  assert.match(total, /2 min 22 s.*Tempo total/);
  b.nodes.monitorRefresh.fire('click'); await b.reply(3, {...payload([done]), generated_at: 1796814000});
  assert.equal(b.nodes.monitorRows.children[0].children[6].textContent, total);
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
  const rows = b.nodes.monitorRows.children;
  assert.match(rows[0].children[6].textContent, /1 h 2 min 3 s/);
  assert.match(rows[1].children[6].textContent, /^0 s/);
  assert.match(rows[2].children[6].textContent, /Duração indisponível/);
  assert.match(rows[3].children[6].textContent, /42 s.*Até o último registro/);
  assert.match(rows[4].children[6].textContent, /1 min 30 s.*Total do processamento.*Desde o processamento/);
});

test('a paused upload shows duration up to its last activity', async () => {
  const b = browser();
  await b.reply(0, payload([item(1, {status:'inactive', queue_state:'waiting', duration_seconds:684, duration_scope:'queue'})]));
  const row = b.nodes.monitorRows.children[0];
  assert.match(row.children[3].textContent, /Sem atualização/);
  assert.match(row.children[6].textContent, /11 min 24 s.*Até a última atividade/);
});

test('the Dev panel attaches the chosen original to the selected paused session', async () => {
  const calls = [];
  const b = browser(async (file, url) => calls.push({file, url}));
  await b.reply(0, payload([
    item(1, {status:'inactive', queue_state:'waiting'}),
    item(2, {status:'success', queue_state:'success'}),
  ]));
  const [paused, done] = b.nodes.monitorRows.children;
  const button = paused.children[3].children.find(child => child.tag === 'button');
  assert.equal(button.textContent, 'Retomar com o arquivo original');
  assert(!done.children[3].children.some(child => child.tag === 'button'));
  button.fire('click');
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
  const row = b.nodes.monitorRows.children[0];
  assert.match(row.children[3].textContent, /Sem partes novas/);
  assert.match(row.children[7].textContent, /Último sinal.*Última parte confirmada em/);
});

test('legacy and missing start dates are labelled without breaking existing rows', async () => {
  const b = browser();
  await b.reply(0, payload([
    item(1, {started_at: 1796810400, start_label: 'Início do processamento'}),
    item(2, {started_at: null}), item(3), item(4, {started_at: 1e100})
  ]));
  const rows = b.nodes.monitorRows.children;
  assert.equal(rows.length, 4);
  assert.match(rows[0].children[5].textContent, /Início do processamento/);
  for (const row of rows.slice(1)) assert.equal(row.children[5].textContent, '—Horário não registrado');
  assert.equal(b.nodes.monitorFailure.hidden, true);
});

test('failed refresh preserves last confirmed rows and automatically schedules recovery', async () => {
  const b = browser(); await b.reply(0, payload());
  b.nodes.monitorRefresh.fire('click');
  await b.reply(1, {}, {ok: false, status: 503});
  assert.equal(b.nodes.monitorRows.children.length, 1);
  assert.match(b.nodes.monitorRows.textContent, /Piloto 1/);
  assert.equal(b.nodes.monitorFailure.hidden, false);
  assert.match(b.nodes.monitorFailure.textContent, /última consulta/);
  const retry = [...b.timers.values()].find(timer => timer.delay === 5000);
  retry.callback();
  await b.reply(2, payload([item(2)]));
  assert.match(b.nodes.monitorRows.textContent, /Piloto 2/);
  assert.equal(b.nodes.monitorFailure.hidden, true);
});

test('search and status filters remain usable while a refresh is pending', async () => {
  const b = browser();
  await b.reply(0, payload([item(1), item(2, {status: 'waiting', queue_state: 'waiting', queue_position: 1})]));
  b.nodes.monitorRefresh.fire('click');
  b.nodes.monitorSearch.value = 'piloto 2'; b.nodes.monitorSearch.fire('input');
  assert.equal(b.nodes.monitorRows.children.length, 1);
  assert.match(b.nodes.monitorRows.textContent, /OS 2/);
  b.nodes.monitorFilter.value = 'error'; b.nodes.monitorFilter.fire('change');
  assert.equal(b.nodes.monitorRows.children.length, 0);
  assert.equal(b.nodes.monitorEmpty.hidden, false);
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
  assert.equal(b.nodes.monitorRows.children.length, 1);
  assert.equal(b.nodes.monitorFailure.hidden, false);
  b.nodes.monitorRefresh.fire('click');
  await b.reply(2, {items: null});
  assert.equal(b.nodes.monitorRows.children.length, 1);
});
