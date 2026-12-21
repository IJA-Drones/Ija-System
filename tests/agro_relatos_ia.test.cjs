const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../app/static/js/agro-relatos-ia.js'), 'utf8');
const videoSource = fs.readFileSync(path.join(__dirname, '../app/static/js/agro-live-video.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));
const revision = 9007199254740992n;

// Run the production page against a manual clock. Network replies and bitmap
// decoding can finish in any order without wall clock sleeps or a browser.
function page({ video = false, secure = true, supported = true, refresh = 16 } = {}) {
  let now = 0;
  let timer = 0;
  const timers = new Map();
  const nodes = new Map();
  const requests = [];
  const painted = [];
  const drawTimes = [];
  const closed = [];
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, Object.assign(new EventTarget(), {
      dataset: {}, textContent: '', hidden: false, querySelector: node,
      querySelectorAll: () => [], remove() { this.removed = true; },
      emit(type) { this.dispatchEvent(new Event(type)); },
    }));
    return nodes.get(id);
  }
  const document = node('document');
  document.getElementById = id => id === 'ri-codigo' ? null : node(id);
  node('ri-drone').value = '/agro/relatos-ia/controles/synthetic/ao-vivo';
  node('ri-drone').selectedOptions = [{ textContent: 'Drone de teste' }];
  node('canvas').getContext = () => ({
    drawImage(image) { painted.push(image.id); drawTimes.push(now); }
  });
  function schedule(fn, delay, repeat = false) {
    timers.set(++timer, { fn, due: now + delay, repeat: repeat && delay });
    return timer;
  }
  async function advance(ms) {
    const end = now + ms;
    while (true) {
      const next = [...timers.entries()].sort((a, b) => a[1].due - b[1].due)[0];
      if (!next || next[1].due > end) break;
      const [key, task] = next;
      now = task.due;
      if (task.repeat) task.due += task.repeat;
      else timers.delete(key);
      task.fn();
      await flush();
    }
    now = end;
  }
  const decoders = [];
  node('window').isSecureContext = secure;
  vm.runInNewContext((video ? videoSource : '') + source, {
    document, window: node('window'), AbortController, performance: { now: () => now },
    requestAnimationFrame: callback => schedule(callback, refresh), cancelAnimationFrame: id => timers.delete(id),
    VideoDecoder: class {
      static async isConfigSupported() { return { supported }; }
      constructor(callbacks) {
        Object.assign(this, callbacks, { state: 'unconfigured', decodeQueueSize: 0, frames: [] });
        decoders.push(this);
      }
      configure({ codec }) { this.codec = codec; this.state = 'configured'; }
      close() { this.state = 'closed'; }
      decode({ timestamp, type }) {
        assert.equal(this.state, 'configured');
        if (!this.frames.length) assert.equal(type, 'key');
        this.frames.push(timestamp);
        this.output({ timestamp, displayWidth: 1280, displayHeight: 720, id: timestamp,
          close: () => closed.push(timestamp) });
      }
    },
    EncodedVideoChunk: class { constructor(options) { Object.assign(this, options); } },
    setTimeout: schedule, setInterval: (fn, ms) => schedule(fn, ms, true),
    clearTimeout: id => timers.delete(id), clearInterval: id => timers.delete(id),
    fetch: (url, options) => new Promise((resolve, reject) => {
      requests.push({ ...options, resolve, sent: now });
      options.signal.addEventListener('abort', () => reject(new Error('aborted')));
    }),
    createImageBitmap: async ({ id, gate }) => {
      await gate;
      return { id, width: 1280, height: 720, close: () => closed.push(id) };
    },
  });
  async function reply(index, order, id, { age = 0, status = 200, gate, interval = 83, stream, data } = {}) {
    const headers = new Headers({ 'Content-Type': stream ? 'application/octet-stream' : 'image/jpeg' });
    if (stream) {
      headers.set('X-Live-Stream', stream);
      headers.set('X-Frame-Age-Ms', String(age));
    }
    if (order !== null) headers.set('X-Live-Revision', String(revision + BigInt(order)));
    if (id) {
      headers.set('ETag', '"' + id + '"');
      headers.set('X-Frame-Age-Ms', String(age));
      headers.set('X-Frame-Interval-Ms', String(interval));
    }
    requests[index].resolve({ status, headers, blob: async () => ({ id, gate }),
      arrayBuffer: async () => { await gate; return Uint8Array.from(data).buffer; } });
    await flush();
  }
  assert.equal(requests.length, 0);
  node('ri-assistir').emit('click');
  return { node, reply, advance, requests, painted, drawTimes, closed, decoders };
}

test('latency hides behind at most four paced requests and stopping cancels all', async () => {
  const { node, advance, reply, requests, painted } = page();
  await advance(190);
  assert.equal(requests.length, 1);
  await reply(0, 0, 'a');
  await advance(500);
  assert.equal(requests.length, 5);
  assert.ok(requests.slice(1).every((r, i) => r.sent - requests[i].sent >= 70));
  assert.ok(requests.slice(1).every(r => r.headers['If-None-Match'] === '"a"'));
  node('ri-parar').emit('click');
  assert.ok(requests.slice(1).every(r => r.signal.aborted));
  await advance(5000);
  assert.equal(requests.length, 5);
  assert.deepEqual(painted, ['a']);
  assert.equal(node('ri-fps').textContent, '');
});

test('serial fallback until revisions are supported, and after a server downgrade', async () => {
  const { advance, reply, requests } = page();
  await reply(0, null, 'a');
  await advance(500);
  assert.equal(requests.length, 2);
  await reply(1, 1, 'b');
  await advance(300);
  assert.equal(requests.length, 6);
  await reply(2, null, 'c');
  assert.ok(requests.slice(3).every(r => r.signal.aborted));
  await advance(1700);
  assert.equal(requests.length, 7);
});

test('late responses, decodes and duplicate JPEGs cannot regress the image or inflate FPS', async () => {
  const { node, advance, reply, painted, closed } = page();
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await reply(0, 0, 'a');
  await advance(310);
  await reply(2, 1, 'b', { gate });
  await reply(3, 3, 'c');
  await reply(1, 2, 'older');
  await reply(4, 4, 'c');
  release();
  await flush();
  assert.deepEqual(painted, ['a', 'c']);
  assert.deepEqual(closed.sort(), ['a', 'b', 'c']);
  await advance(690);
  assert.equal(node('ri-fps').textContent, 'JPEG · 1280 × 720 · 1 fps');
  node('document').hidden = true;
  node('document').emit('visibilitychange');
  assert.equal(node('canvas').width, 0);
  assert.equal(node('ri-fps').textContent, '');
});

test('a stop response invalidates delayed frames and the latest revision wins across workers', async () => {
  const { node, advance, reply, requests, painted } = page();
  await reply(0, 0, 'a');
  await advance(230);
  await reply(2, 3, null, { status: 204 });
  await reply(1, 2, 'old');
  await reply(3, 1, 'older');
  assert.deepEqual(painted, ['a']);
  assert.equal(node('canvas').width, 0);
  await advance(900);
  assert.equal(requests.length, 4);
  await advance(100);
  await reply(4, 4, 'new');
  assert.deepEqual(painted, ['a', 'new']);
});

test('a repeated ETag cannot renew the four-second lifetime and stale frames are ignored', async () => {
  const { node, advance, reply, painted } = page();
  await reply(0, 0, 'a', { age: 2800 });
  await advance(850);
  await reply(1, 1, 'a', { status: 204, age: 3650 });
  await advance(350);
  assert.equal(node('canvas').width, 0);
  assert.equal(node('ri-live-estado').textContent, 'Sem sinal');
  await advance(1100);
  await reply(2, 2, 'stale', { age: 3900 });
  assert.deepEqual(painted, ['a']);
});

test('expiry drops a stalled server clock and aborts old decodes before accepting lower revisions', async () => {
  const { advance, reply, requests, painted, closed } = page();
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await reply(0, 1000, 'first', { age: 2800 });
  await advance(800);
  await reply(1, 1001, 'old', { gate });
  await advance(400);
  assert.ok(requests[1].signal.aborted);
  await advance(600);
  assert.equal(requests[2].headers['If-None-Match'], undefined);
  await reply(2, 1, 'fresh');
  release();
  await flush();
  assert.deepEqual(painted, ['first', 'fresh']);
  assert.ok(closed.includes('old'));
});

test('a server restart while waiting for a pilot cannot block the first frame forever', async () => {
  const { advance, reply, painted } = page();
  await reply(0, 1000, null, { status: 204 });
  for (let i = 1; i <= 4; i++) {
    await advance(1000);
    await reply(i, i, 'untrusted');
  }
  assert.deepEqual(painted, []);
  await advance(1000);
  await reply(5, 5, 'live');
  assert.deepEqual(painted, ['live']);
});

test('a delayed decode cannot cross sessions when the selected drone changes', async () => {
  const { node, advance, reply, requests, painted, closed } = page();
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await reply(0, 0, 'first');
  await advance(160);
  await reply(1, 1, 'slow', { gate });
  node('ri-drone').emit('change');
  assert.ok(requests[2].signal.aborted);
  node('ri-assistir').emit('click');
  await reply(3, 0, 'second');
  release();
  await flush();
  assert.deepEqual(painted, ['first', 'second']);
  assert.ok(closed.includes('slow'));
  await advance(250);
  node('document').hidden = true;
  node('document').emit('visibilitychange');
  assert.ok(requests.slice(4).every(request => request.signal.aborted));
});

test('no frame means one poll per second, including on the first connection', async () => {
  const { advance, reply, requests } = page();
  await reply(0, 0, null, { status: 204 });
  await advance(990);
  assert.equal(requests.length, 1);
  await advance(2600);
  assert.equal(requests.length, 2);
});

test('rate limiting slows down even with a successful response still pending', async () => {
  const { advance, reply, requests } = page();
  await reply(0, 0, 'start');
  await advance(180);
  await reply(2, 2, null, { status: 429 });
  await reply(1, 1, 'ok');
  await advance(990);
  assert.equal(requests.length, 3);
  await advance(50);
  assert.equal(requests.length, 4);
});

test('slow decoding pauses new downloads and same-tag replies share one decode', async () => {
  const { advance, reply, requests, painted, closed } = page();
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await reply(0, 0, 'first');
  await advance(160);
  await reply(1, 1, 'next', { gate });
  await reply(2, 2, 'next');
  await advance(600);
  assert.equal(requests.length, 3);
  release();
  await flush();
  assert.deepEqual(painted, ['first', 'next']);
  assert.deepEqual(closed, ['first', 'next']);
  await advance(15);
  assert.equal(requests.length, 4);
});

for (const status of [401, 403, 404]) {
  test('access failure ' + status + ' clears the stream and aborts all pending requests', async () => {
    const { node, advance, reply, requests } = page();
    await reply(0, 0, 'start');
    await advance(310);
    await reply(2, 1, null, { status });
    assert.ok(requests.slice(1).every(request => request.signal.aborted));
    assert.equal(node('canvas').width, 0);
    assert.equal(node('ri-fps').textContent, '');
    assert.equal(!!node('.ri-paineis').removed, status !== 404);
  });
}

function batch(sequence, key = false, fps = 30) {
  const count = fps / 6;
  const records = Array.from({ length: count }, (_, i) => {
    const idr = key && !i;
    const payload = Buffer.from(idr ? [0, 0, 0, 1, 0x67, 0x42, 0xc0, 0x1f] : [0, 0, 1, 0x41]);
    const header = Buffer.alloc(13);
    header[0] = Number(idr);
    const displayTick = Math.round(((sequence - 1) * count + i) * 60 / fps);
    header.writeBigUInt64BE(BigInt(10000000000 + Math.round(displayTick * 1e6 / 60)), 1);
    header.writeUInt32BE(payload.length, 9);
    return Buffer.concat([header, payload]);
  });
  const data = Buffer.concat(records);
  const header = Buffer.alloc(8);
  header.writeUInt32BE(sequence, 0);
  header.writeUInt32BE(data.length, 4);
  return Buffer.concat([header, data]);
}

test('unsupported codecs and insecure origins never request AVC', async () => {
  for (const options of [{ secure: false }, { supported: false }]) {
    const { requests } = page({ video: true, ...options });
    await flush();
    assert.equal(requests[0].headers['X-Live-Video'], undefined);
  }
});

test('AVC startup fetches the initial keyframe promptly and keeps the first half second', async () => {
  const { reply, advance, requests, painted } = page({ video: true });
  await flush();
  await reply(0, 1, null, { status: 204 });
  await advance(180);
  assert.equal(requests.length, 2);
  await reply(1, 2, null, { stream: 'warm', data: Buffer.concat([batch(1, true), batch(2), batch(3)]) });
  await advance(650);
  assert.equal(painted.length, 15);
  assert.equal(painted[0], 10000000000);
});

for (const fps of [30, 36, 60]) {
  test('AVC renders a ' + fps + ' fps source captured from a 60 Hz display at its original rate', async () => {
    const { reply, advance, requests, painted, drawTimes, closed, node } = page({ video: true, refresh: 1000 / 60 });
    await flush();
    for (let seq = 1; seq <= 12; seq++) {
      assert.equal(Number(requests[seq - 1].headers['X-Live-After'] || 0), seq - 1);
      await reply(seq - 1, seq, null, { stream: 'sixty-hz', data: batch(seq, seq % 6 === 1, fps) });
      await advance(1000 / 6);
    }
    await advance(400);
    assert.equal(painted.length, 2 * fps);
    assert.equal(new Set(painted).size, painted.length);
    assert.ok(painted.every((pts, i) => !i || pts > painted[i - 1]));
    assert.deepEqual(closed, painted);
    const measured = (drawTimes.length - 1) * 1000 / (drawTimes.at(-1) - drawTimes[0]);
    assert.ok(Math.abs(measured - fps) < 1, String(measured));
    assert.match(node('ri-fps').textContent, /^H\.264 · 1280 × 720 · [\d,]+ fps$/);
  });
}

test('AVC uses PTS playback and only acknowledges contiguous batches, including late arrivals', async () => {
  const { requests, reply, advance, painted, decoders, node, closed } = page({ video: true });
  const stream = 'pilot-a';
  await flush();
  assert.equal(requests[0].headers['X-Live-Video'], 'avc');
  await reply(0, 1, null, { stream, data: Buffer.concat([batch(5, true), batch(7)]) });
  await advance(150);
  assert.equal(painted.length, 0);
  assert.equal(requests[1].headers['X-Live-After'], '5');
  assert.equal(requests[1].headers['X-Live-Stream'], stream);
  await reply(1, 2, null, { stream, data: Buffer.concat([batch(6), batch(7)]) });
  await advance(150);
  assert.equal(requests[2].headers['X-Live-After'], '7');
  assert.ok(painted.length > 0 && painted.length < 5);
  await reply(2, 3, null, { stream, status: 204 });
  await advance(450);
  assert.equal(decoders.length, 1);
  assert.equal(decoders[0].codec, 'avc1.42c01f');
  assert.equal(painted.length, 15);
  assert.equal(new Set(painted).size, painted.length);
  assert.deepEqual(closed, painted);
  assert.equal(node('canvas').width, 1280);
  await reply(3, 4, null, { status: 204 });
  assert.equal(decoders[0].state, 'closed');
  assert.equal(node('canvas').width, 0);
});

test('a batch arriving after the 260 ms gap timeout can complete a preserved reference chain', async () => {
  const { reply, advance, requests, decoders, painted } = page({ video: true });
  const stream = 'delayed';
  await flush();
  await reply(0, 1, null, { stream, data: Buffer.concat([batch(1, true), batch(3)]) });
  await advance(310);
  assert.equal(requests[1].headers['X-Live-After'], '1');
  await reply(1, 2, null, { stream, data: batch(2) });
  await advance(550);
  assert.equal(requests[2].headers['X-Live-After'], '3');
  assert.equal(decoders.length, 1);
  assert.equal(painted.length, 15);
  assert.ok(painted.every((pts, i) => !i || pts > painted[i - 1]));
});

test('a late delta without a reference still waits for an IDR', async () => {
  const { reply, advance, requests, decoders, painted } = page({ video: true });
  const stream = 'no-reference';
  await flush();
  await reply(0, 1, null, { stream, data: batch(3) });
  await advance(310);
  await reply(1, 2, null, { stream, data: batch(2) });
  await advance(350);
  assert.equal(requests[2].headers['X-Live-After'], undefined);
  assert.equal(decoders.length, 0);
  await reply(2, 3, null, { stream, data: batch(4, true) });
  await advance(550);
  assert.equal(decoders.length, 1);
  assert.equal(painted.length, 5);
});

test('gaps restart from an IDR and changing stream never mixes reference frames', async () => {
  const { reply, advance, requests, decoders, node, painted } = page({ video: true });
  const stream = 'original';
  await flush();
  await reply(0, 1, null, { stream, data: batch(1, true) });
  await advance(150);
  await reply(1, 2, null, { stream, data: Buffer.concat([batch(3), batch(4, true)]) });
  await advance(150);
  assert.equal(requests[2].headers['X-Live-After'], '1');
  await reply(2, 3, null, { stream, status: 204 });
  await advance(260);
  assert.equal(requests[3].headers['X-Live-After'], '4');
  assert.equal(decoders[0].state, 'closed');
  assert.equal(decoders.length, 2);
  await reply(3, 4, null, { stream: 'replacement', data: batch(1, true) });
  assert.equal(decoders[1].state, 'closed');
  await advance(140);
  assert.equal(requests[4].headers['X-Live-Stream'], 'replacement');
  node('document').hidden = true;
  node('document').emit('visibilitychange');
  assert.equal(decoders[2].state, 'closed');
  const count = painted.length;
  await advance(1000);
  assert.equal(painted.length, count);
  assert.equal(node('canvas').width, 0);
});

test('a corrupt batch or decoder failure automatically retries the same drone as JPEG', async () => {
  for (const broken of [true, false]) {
    const { reply, advance, requests, decoders, painted } = page({ video: true });
    await flush();
    await reply(0, 1, null, { stream: 'avc', data: broken ? Buffer.alloc(8) : batch(1, true) });
    if (!broken) {
      await advance(110);
      decoders[0].error();
      assert.equal(decoders[0].state, 'closed');
    }
    await advance(130);
    assert.equal(requests[1].headers['X-Live-Video'], undefined);
    assert.equal(requests[1].headers['X-Live-Stream'], undefined);
    await reply(1, 2, 'jpeg');
    assert.deepEqual(painted, ['jpeg']);
  }
});

test('a transient decoder failure keeps JPEG playing until AVC can resume with a fresh keyframe', async () => {
  const { node, reply, advance, requests, decoders, painted } = page({ video: true });
  await flush();
  await reply(0, 1, null, { stream: 'original', data: batch(1, true) });
  await advance(110);
  decoders[0].error();
  await advance(0);
  for (let i = 1; i <= 50; i++) {
    assert.equal(requests[i].headers['X-Live-Video'], undefined);
    await reply(i, i + 1, 'jpeg-' + i, { interval: 114 });
    await advance(100);
  }
  assert.equal(requests[51].headers['X-Live-Video'], 'avc');
  assert.equal(requests[51].headers['X-Live-After'], undefined);
  assert.equal(requests[51].headers['X-Live-Stream'], undefined);
  assert.equal(painted.at(-1), 'jpeg-50');
  assert.equal(node('canvas').width, 1280);
  assert.match(node('ri-fps').textContent, /^JPEG · /);
  await reply(51, 52, 'jpeg-still', { interval: 114 });
  assert.equal(painted.at(-1), 'jpeg-still');
  await advance(100);
  await reply(52, 53, null, { stream: 'recovered', status: 204 });
  assert.equal(node('canvas').width, 1280);
  assert.match(node('ri-fps').textContent, /^JPEG · /);
  await advance(180);
  await reply(53, 54, null, { stream: 'recovered', data: Buffer.concat([batch(1, true), batch(2)]) });
  await advance(700);
  assert.equal(decoders.length, 2);
  assert.equal(decoders[0].state, 'closed');
  assert.equal(painted.length, 61);
  assert.equal(node('ri-fps').textContent, 'H.264 · 1280 × 720');
});

test('repeated AVC failures increase the delay, then stay on JPEG for this session', async () => {
  const { reply, advance, requests } = page({ video: true });
  await flush();
  let i = 0;
  for (const delay of [5000, 15000, 45000, 60000]) {
    const start = requests[i].sent;
    assert.equal(requests[i].headers['X-Live-Video'], 'avc');
    await reply(i, i, null, { stream: 'broken', data: Buffer.alloc(8) });
    await advance(100);
    i++;
    while (requests[i].sent - start < delay) {
      assert.equal(requests[i].headers['X-Live-Video'], undefined);
      await reply(i, i, null, { status: 204 });
      await advance(1000);
      i++;
    }
  }
  assert.equal(requests[i].headers['X-Live-Video'], undefined);
});

test('stopping or hiding the viewer during a JPEG fallback prevents any automatic resume', async () => {
  for (const hidden of [true, false]) {
    const { node, reply, advance, requests } = page({ video: true });
    await flush();
    await reply(0, 1, null, { stream: 'broken', data: Buffer.alloc(8) });
    await advance(100);
    if (hidden) {
      node('document').hidden = true;
      node('document').emit('visibilitychange');
    } else node('ri-parar').emit('click');
    await advance(18000);
    assert.equal(requests[1].signal.aborted, true);
    assert.equal(requests.length, 2);
    assert.equal(node('canvas').width, 0);
    assert.equal(node('ri-fps').textContent, '');
  }
});
