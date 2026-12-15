const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const liveSource = fs.readFileSync(path.join(__dirname, '../app/resources/larvascan/live.js'), 'utf8')
  .replaceAll('export function ', 'function ');
const recordedSource = fs.readFileSync(path.join(__dirname, '../app/resources/larvascan/openai-video.js'), 'utf8')
  .replace(/^import .*?;\n/, '').replaceAll('export function ', 'function ');

const water = { label: 'agua_visivel', x: 250, y: 175, width: 210, height: 160, score: .8 };
const secondWater = { ...water, x: 590 };
const larva = { label: 'larva', x: 315, y: 260, width: 12, height: 22, score: .8, movimento: true };

function sceneLuma(u, v, light = 0, scene = 0) {
  return scene === 0 ?
    125 + light + 30 * Math.cos(95 * u + 43 * v) + 26 * Math.sin(73 * u - 79 * v) +
      22 * Math.sin(53 * u + 37 * v) + 28 * Math.sin(16 * u + 31 * v) :
    125 + 45 * Math.sin(39 * u + 14 * v) + 35 * Math.cos(69 * u - 37 * v);
}

async function videoMonitor({ recorded = false, reviewSource, secondLook = false, waitForReviewBitmap } = {}) {
  let nextAnimation;
  let nextVideoFrame;
  let worker;
  const elements = new Map();
  const painted = [];
  const seeks = [];
  const colors = { '#57d7ff': 'agua_visivel', '#b9ff72': 'larva', '#fed15c': 'possivel_acumulo' };
  const overlay = {
    setTransform() {}, setLineDash() {}, fillRect() {}, fillText() {},
    clearRect() { painted.length = 0; },
    measureText() { return { width: 64 }; },
    strokeRect(x, y, width, height) {
      if (colors[this.strokeStyle]) painted.push({ label: colors[this.strokeStyle], x, y, width, height });
    },
  };
  function element(id) {
    if (!elements.has(id)) {
      const listeners = new Map();
      elements.set(id, {
        clientWidth: 960, clientHeight: 720,
        setAttribute() {},
        addEventListener(name, listener) { listeners.set(name, listener); },
        fire(name) { listeners.get(name)?.(); },
        getContext() { return overlay; },
      });
    }
    return elements.get(id);
  }
  const video = Object.assign(element('video'), {
    videoWidth: 960, videoHeight: 720, readyState: 4, paused: false, currentTime: 0,
    srcObject: recorded ? null : {}, currentSrc: reviewSource, shiftX: 0, light: 0, scene: 0,
    pause() { this.paused = true; this.fire('pause'); },
    async play() { this.paused = false; this.fire('playing'); },
  });
  if (reviewSource) {
    video.requestVideoFrameCallback = callback => { nextVideoFrame = callback; return 1; };
    video.cancelVideoFrameCallback = () => { nextVideoFrame = undefined; };
  }
  const sandbox = {
    devicePixelRatio: 1,
    AbortController, setTimeout, clearTimeout,
    performance: { now: () => 100000 },
    HTMLMediaElement: { HAVE_CURRENT_DATA: 2 },
    document: {
      getElementById: element,
      querySelector: () => null,
      createElement: tag => tag === 'video' ? {
        readyState: 4, videoWidth: 960, videoHeight: 720, duration: 30, time: 0,
        shiftX: 0, light: 0, scene: 0,
        get currentTime() { return this.time; },
        set currentTime(time) { this.time = time; seeks.push(time); this.readerListeners?.get('seeked')?.(); },
        addEventListener(name, listener) { (this.readerListeners ??= new Map()).set(name, listener); },
        removeEventListener(name) { this.readerListeners?.delete(name); },
      } : ({ getContext() {
        let image;
        return {
          drawImage(source) { image = source; },
          getImageData(_x, _y, width, height) {
            const data = new Uint8ClampedArray(width * height * 4);
            for (let y = 0; y < height; y++) {
              for (let x = 0; x < width; x++) {
                const u = x / width - image.shiftX;
                const v = y / height;
                const value = sceneLuma(u, v, image.light, image.scene);
                data.fill(value, 4 * (y * width + x), 4 * (y * width + x) + 3);
              }
            }
            return { data };
          },
        };
      } }),
    },
    window: { Worker: true, OffscreenCanvas: true, createImageBitmap: true },
    fetch: async () => ({ ok: true, json: async () => ({
      areas: true, runtime: true, larvas: true, segundaLeituraOpenAI: secondLook,
    }) }),
    Worker: class {
      constructor() { worker = this; }
      addEventListener() {}
      postMessage(message, transfer) {
        if (message.type === 'gap') {
          this.gap = message;
          this.gapTransfer = transfer;
        }
        if (message.type === 'review') this.review = message;
        if (message.type === 'review-neighbors') {
          this.expandedReview = message;
          this.expandedTransfer = transfer;
          this.expandedCount = (this.expandedCount ?? 0) + 1;
        }
        if (message.type === 'cancel-review') this.cancelReview = message;
        if (message.type === 'frame') {
          this.frame = message;
          this.transfer = transfer;
        }
      }
      terminate() {}
    },
    createImageBitmap: async (source, options) => {
      if (source !== video && waitForReviewBitmap) await waitForReviewBitmap();
      return {
        shiftX: source.shiftX, scene: source.scene, light: source.light,
        width: options?.resizeWidth ?? source.videoWidth, height: options?.resizeHeight ?? source.videoHeight,
        close() {},
      };
    },
    requestAnimationFrame(callback) { nextAnimation = callback; return 1; },
    cancelAnimationFrame() {},
  };
  const createLiveMonitor = vm.runInNewContext(liveSource + '\ncreateLiveMonitor;', sandbox);
  createLiveMonitor(video, secondLook ? { openaiUrl: '/larvascan/openai' } : {}).show();
  element('live-toggle').fire('click');
  await new Promise(setImmediate);
  worker.onmessage({ data: { type: 'ready' } });

  return {
    video, painted, seeks, monitorElement: element,
    get request() { return worker.frame; },
    get gap() { return worker.gap; },
    get gapTransfer() { return worker.gapTransfer; },
    get reviewRequest() { return worker.review; },
    get expandedReview() { return worker.expandedReview; },
    get expandedTransfer() { return worker.expandedTransfer; },
    get expandedCount() { return worker.expandedCount ?? 0; },
    get cancellation() { return worker.cancelReview; },
    get transfer() { return worker.transfer; },
    get toggle() { return element('live-toggle'); },
    get status() { return element('live-status').textContent; },
    present(mediaTime) { nextVideoFrame?.(0, { mediaTime }); },
    async advance(time, changes, now = Math.round(time * 1000) + 1) {
      Object.assign(video, changes, { currentTime: time });
      nextAnimation(now);
      await new Promise(setImmediate);
    },
    reply(boxes, type = 'result', details = {}) {
      const { id, bitmap } = worker.frame;
      worker.onmessage({ data: { type, id, boxes, width: bitmap.width, height: bitmap.height, ...details } });
    },
    replyToGap(time, boxes, recapturedReferences) {
      const { id, frames } = worker.gap;
      const { width, height } = frames.find(frame => frame.time === time && frame.inspect).bitmap;
      worker.onmessage({ data: { type: 'result', id, boxes, width, height, reviewReason: 'movimento',
        recapturedTime: time, recapturedReferences } });
    },
  };
}

test('recaptura os tempos apresentados durante a reprodução e pausa no quadro que motivou a revisão', async () => {
  const monitor = await videoMonitor({ recorded: true, reviewSource: 'blob:amostra' });
  monitor.present(5.007);
  await monitor.advance(5.02);
  for (const time of [5.04, 5.073, 5.107, 5.14, 5.173, 5.207, 5.24, 5.273, 5.307, 5.34, 5.373, 5.407]) {
    monitor.present(time);
  }
  await monitor.advance(5.7);
  monitor.reply([water], 'result', { movimento: { hasReference: true } });
  await new Promise(setImmediate);

  const anchors = monitor.gap.frames.filter(frame => frame.inspect);
  assert.equal(anchors.map(frame => frame.time).join(','), '5.173,5.107');
  assert.ok(monitor.gap.frames.some(frame => !frame.inspect && frame.referenceFor === 5.173 && frame.time > 5.173));
  assert.ok(monitor.gap.frames.some(frame => !frame.inspect && frame.referenceFor === 5.107 && frame.time < 5.107));
  assert.equal(new Set(monitor.gapTransfer).size, monitor.gapTransfer.length);
  assert.equal(monitor.video.currentTime, 5.7);
  assert.equal(monitor.video.paused, false);
  monitor.replyToGap(5.173, [water], [5.073, 5.273]);
  assert.equal(monitor.video.paused, true);
  assert.ok(Math.abs(monitor.video.currentTime - 5.177) < .000001);
  await new Promise(setImmediate);
  const reviewed = monitor.reviewRequest.neighbors.map(frame => frame.time);
  assert.ok(reviewed.length);
  assert.ok(reviewed.every(time => Math.abs(time - 5.073) >= .02 && Math.abs(time - 5.273) >= .02));
});

test('analisa o vídeo enquanto a leitura de uma lacuna aguarda os quadros', async () => {
  let releaseReader;
  const reading = new Promise(resolve => { releaseReader = resolve; });
  const monitor = await videoMonitor({ recorded: true, reviewSource: 'blob:amostra', waitForReviewBitmap: () => reading });
  monitor.present(5.007);
  await monitor.advance(5.02);
  const beforeGap = monitor.request.id;
  for (const time of [5.04, 5.107, 5.173, 5.273, 5.373, 5.407]) monitor.present(time);
  await monitor.advance(5.7);
  monitor.reply([water], 'result', { movimento: { hasReference: true } });

  monitor.present(5.74);
  await monitor.advance(5.75);
  const duringGap = monitor.request.id;
  assert.notEqual(duringGap, beforeGap);
  releaseReader();
  await new Promise(setImmediate);
  assert.equal(monitor.gap, undefined);

  monitor.reply([water], 'result', { movimento: { hasReference: true } });
  await monitor.advance(5.92);
  assert.equal(monitor.request.id, duringGap);
  assert.deepEqual(Array.from(monitor.gap.frames.filter(frame => frame.inspect), frame => frame.time), [5.173, 5.107]);
});

test('recaptura um quadro já apresentado antes do último quadro analisado', async () => {
  const monitor = await videoMonitor({ recorded: true, reviewSource: 'blob:amostra' });
  monitor.present(4.48);
  await monitor.advance(4.49);
  monitor.reply([water]);
  for (const time of [4.773, 4.807, 4.84, 4.907, 4.94, 4.973, 5.007]) monitor.present(time);
  await monitor.advance(5.02);
  for (const time of [5.073, 5.107, 5.173, 5.207, 5.273, 5.34, 5.407]) monitor.present(time);
  await monitor.advance(5.7);
  monitor.reply([], 'result', { movimento: { hasReference: true, compared: 1, candidates: 1 } });
  await new Promise(setImmediate);

  const frames = monitor.gap.frames;
  assert.deepEqual(Array.from(frames.filter(frame => frame.inspect), frame => frame.time), [4.907]);
  assert.ok(frames.some(frame => !frame.inspect && frame.referenceFor === 4.907 && frame.time < 4.907));
});

test('pausa no quadro analisado, espera pelo pente-fino e mostra a contagem sem retomar sozinho', async () => {
  const monitor = await videoMonitor({ recorded: true });
  const message = monitor.monitorElement('live-review-status');
  const resume = monitor.monitorElement('live-resume');
  const panel = monitor.monitorElement('live-review');
  await monitor.advance(1);
  const { id } = monitor.request;
  await monitor.advance(1.7);
  monitor.reply([larva], 'result', { reviewReason: 'grupo' });
  assert.equal(monitor.video.paused, true);
  assert.equal(monitor.video.currentTime, 1);
  monitor.video.fire('seeking');
  assert.equal(monitor.reviewRequest.id, id);
  assert.equal(panel.hidden, false);
  assert.equal(resume.disabled, true);
  assert.match(message.textContent, /Confirmando a contagem/);
  await monitor.advance(1);
  assert.equal(monitor.request.id, id);

  const larvae = Array.from({ length: 4 }, (_, index) => ({ ...larva, x: larva.x + index * 20 }));
  monitor.reply(larvae, 'review-result', { count: larvae.length, movimento: { hasReference: true } });
  assert.equal(monitor.video.paused, true);
  assert.equal(resume.disabled, false);
  assert.match(message.textContent, /4 possíveis larvas com movimento confirmado/);
  resume.fire('click');
  await monitor.advance(1.25);
  assert.equal(monitor.video.paused, false);
  assert.equal(panel.hidden, true);
  assert.equal(monitor.request.revisaoAutomatica.larvas, false);
});

test('a água com indícios de sujeira pausa sem criar caixa de larva e a busca cancela uma revisão em andamento', async () => {
  const monitor = await videoMonitor({ recorded: true });
  const message = monitor.monitorElement('live-review-status');
  const panel = monitor.monitorElement('live-review');
  await monitor.advance(2);
  monitor.reply([water], 'result', { reviewReason: 'agua' });
  assert.match(message.textContent, /Água com indícios/);
  assert.equal(monitor.video.paused, true);
  assert.ok(monitor.painted.every(box => box.label === 'agua_visivel'));

  monitor.video.currentTime = 10;
  monitor.video.fire('seeking');
  monitor.reply([larva], 'review-result', { count: 1, movimento: { hasReference: true } });
  assert.equal(panel.hidden, true);
  assert.equal(monitor.painted.length, 0);
});

test('a revisão mostra o quadro anterior que encontrou e retoma do ponto da pausa automática', async () => {
  const monitor = await videoMonitor({ recorded: true });
  await monitor.advance(12);
  await monitor.advance(12.6);
  monitor.reply([], 'result', { reviewReason: 'movimento' });
  monitor.reply([larva], 'review-result', { reviewTime: 11.5, count: 1, movimento: { hasReference: true } });
  assert.equal(monitor.video.currentTime, 11.5);
  monitor.video.fire('seeking');
  assert.equal(monitor.monitorElement('live-review').hidden, false);
  monitor.monitorElement('live-resume').fire('click');
  assert.equal(monitor.video.currentTime, 12);
  assert.equal(monitor.video.paused, false);
});

test('o pente-fino amplia uma busca inconclusiva para quadros pontuais até cinco segundos e retoma do ponto original', async () => {
  const monitor = await videoMonitor({ recorded: true, reviewSource: 'blob:amostra' });
  await monitor.advance(12);
  monitor.reply([], 'result', { reviewReason: 'movimento' });
  await new Promise(setImmediate);
  assert.equal(monitor.reviewRequest.expand, true);
  assert.equal(monitor.expandedReview, undefined);
  assert.ok(monitor.seeks.every(time => Math.abs(time - 12) < 2.5));

  monitor.reply([], 'review-expand');
  monitor.reply([], 'review-expand');
  await new Promise(setImmediate);
  const { neighbors } = monitor.expandedReview;
  const inspectedTimes = Array.from(neighbors.filter(frame => frame.inspect), frame => frame.time);
  assert.deepEqual(inspectedTimes, [9.5, 14.5, 7, 17]);
  assert.ok(neighbors.every(frame => frame.time >= 7 && frame.time <= 17));
  assert.equal(new Set(monitor.expandedTransfer).size, monitor.expandedTransfer.length);
  assert.equal(monitor.expandedCount, 1);

  monitor.reply([larva], 'review-result', { reviewTime: 17, count: 1, movimento: { hasReference: true } });
  assert.equal(monitor.video.currentTime, 17);
  monitor.monitorElement('live-resume').fire('click');
  assert.equal(monitor.video.currentTime, 12);
  assert.equal(monitor.video.paused, false);
});

test('ao voltar para um quadro concluído a revisão apresenta o resultado sem recontar e respeita a troca de vídeo', async () => {
  const monitor = await videoMonitor({ recorded: true, reviewSource: 'blob:amostra' });
  const status = monitor.monitorElement('live-review-status');
  await monitor.advance(12);
  monitor.reply([], 'result', { reviewReason: 'larva' });
  await new Promise(setImmediate);
  const { id } = monitor.request;
  const completed = { count: 1, movimento: { hasReference: true } };
  monitor.reply([larva], 'review-result', completed);
  assert.match(monitor.monitorElement('live-video-count').textContent, /1$/);

  monitor.monitorElement('live-resume').fire('click');
  await monitor.advance(14);
  monitor.reply([]);
  monitor.video.currentTime = 12.011;
  monitor.video.fire('seeking');
  monitor.video.pause();
  monitor.present(12);
  const afterFirstReview = monitor.request.id;
  await monitor.advance(12.011, undefined, 15001);
  assert.notEqual(afterFirstReview, id);
  assert.equal(monitor.request.id, afterFirstReview);
  assert.match(status.textContent, /1 possível larva com movimento confirmado/);
  assert.match(monitor.monitorElement('live-video-count').textContent, /1$/);

  monitor.video.currentSrc = 'blob:outro';
  monitor.video.fire('emptied');
  monitor.video.fire('pause');
  await monitor.advance(12, undefined, 17001);
  assert.equal(monitor.request.id, 17001);
  assert.equal(monitor.request.revisaoPausada, true);
});

test('a busca ampliada deixa de fora um quadro já revisado com movimento comparável', async () => {
  const monitor = await videoMonitor({ recorded: true, reviewSource: 'blob:amostra' });
  await monitor.advance(14.5);
  monitor.reply([]);
  monitor.video.pause();
  await monitor.advance(14.5, undefined, 14801);
  assert.equal(monitor.request.revisaoPausada, true);
  monitor.reply([], 'review-result', { count: 0, movimento: { hasReference: true } });

  monitor.monitorElement('live-resume').fire('click');
  monitor.video.currentTime = 12;
  monitor.video.fire('seeking');
  await monitor.advance(12, undefined, 16201);
  monitor.reply([], 'result', { reviewReason: 'movimento' });
  await new Promise(setImmediate);
  monitor.reply([], 'review-expand');
  await new Promise(setImmediate);
  const inspectedTimes = Array.from(monitor.expandedReview.neighbors.filter(frame => frame.inspect), frame => frame.time);
  assert.deepEqual(inspectedTimes, [9.5, 7, 17]);
  assert.ok(!monitor.seeks.includes(14.5));
});

test('desligar a revisão libera o vídeo e conserva as marcações durante a reprodução', async () => {
  const monitor = await videoMonitor({ recorded: true });
  const option = monitor.monitorElement('live-auto-review');
  const panel = monitor.monitorElement('live-review');
  assert.equal(option.checked, true);
  await monitor.advance(1);
  assert.equal(monitor.request.revisaoAutomatica.larvas, true);
  monitor.reply([larva], 'result', { reviewReason: 'larva' });
  assert.equal(monitor.video.paused, true);

  monitor.monitorElement('live-skip-reviews').fire('click');
  assert.equal(option.checked, false);
  assert.equal(monitor.video.paused, false);
  assert.equal(panel.hidden, true);
  assert.equal(monitor.cancellation.id, monitor.reviewRequest.id);
  monitor.reply([], 'review-result', { cancelled: true });
  await monitor.advance(2);
  assert.equal(monitor.request.revisaoAutomatica, undefined);
  assert.equal(monitor.request.buscarLarvas, true);
  monitor.reply([larva]);
  assert.deepEqual(monitor.painted.map(box => box.label), ['larva']);

  option.checked = true;
  option.fire('change');
  await monitor.advance(3);
  assert.equal(monitor.request.revisaoAutomatica.larvas, true);
  option.checked = false;
  option.fire('change');
  monitor.reply([larva], 'result', { reviewReason: 'larva' });
  assert.equal(monitor.video.paused, false);
});

test('a pausa manual pede uma nova busca e informa quando só foi possível verificar a forma', async () => {
  const monitor = await videoMonitor({ recorded: true });
  await monitor.advance(1);
  monitor.reply([]);
  monitor.video.pause();
  await monitor.advance(1.2);
  assert.equal(monitor.request.revisaoPausada, true);
  assert.equal(monitor.request.tempoVideo, 1.2);
  monitor.reply([], 'review-progress', { coverage: 8, totalTiles: 20 });
  assert.match(monitor.monitorElement('live-review-status').textContent, /8\/20 recortes/);
  monitor.reply([larva], 'review-result', { count: 1 });
  assert.match(monitor.monitorElement('live-review-status').textContent, /1 possível larva pela forma/);
  assert.equal(monitor.video.paused, true);
});

test('o total do vídeo acompanha a larva em movimento e reaproveita as marcas ao voltar no vídeo', () => {
  const makeCounter = vm.runInNewContext(liveSource + '\ncreateVideoLarvaCounter;');
  const counter = makeCounter();
  function scene(shift = 0) {
    const luma = Uint8Array.from({ length: 96 * 72 }, (_, index) =>
      sceneLuma((index % 96) / 96 - shift, Math.floor(index / 96) / 72));
    return { luma, mean: luma.reduce((sum, value) => sum + value, 0) / luma.length };
  }
  const result = (...boxes) => ({ width: 960, height: 720, boxes });
  const seen = { ...larva, x: 315 };
  const shifted = { ...seen, x: 343 };
  const newLarva = { ...seen, x: 602 };
  assert.equal(counter.update(1, scene(), result(seen)), 1);
  assert.equal(counter.update(1.25, scene(.025), result(shifted, { ...newLarva, movimento: false })), 1);
  assert.equal(counter.update(1.25, scene(.025), result(shifted, newLarva)), 2);
  assert.equal(counter.update(1, scene(), result(seen)), 2);
  assert.equal(counter.update(1.25, scene(.025), result(shifted, newLarva)), 2);
  counter.reset();
  assert.equal(counter.update(1, scene(), result()), 0);
});

test('o vídeo envia três referências de movimento e descarta o histórico ao buscar outro trecho', async () => {
  const monitor = await videoMonitor({ recorded: true });
  await monitor.advance(0);
  for (const time of [.1, .2, .3, .4, .5]) await monitor.advance(time);
  monitor.reply([]);
  await monitor.advance(.6);

  const { bitmap, referencia, referenciaAnterior, referenciaIntermediaria } = monitor.request;
  assert.equal(referencia.tempoVideo, .4);
  assert.equal(referenciaAnterior.tempoVideo, .1);
  assert.equal(referenciaIntermediaria.tempoVideo, .2);
  assert.deepEqual(Array.from(monitor.transfer), [
    bitmap, referencia.bitmap, referenciaAnterior.bitmap, referenciaIntermediaria.bitmap,
  ]);

  monitor.video.fire('seeking');
  monitor.reply([]);
  await monitor.advance(.65);
  await monitor.advance(.8);
  assert.equal(monitor.request.referenciaIntermediaria, undefined);
});

test('a câmera conserva duas áreas de água quando a inferência seguinte omite uma delas', async () => {
  const camera = await videoMonitor();
  await camera.advance(0);
  camera.reply([water, secondWater]);
  assert.equal(camera.painted.length, 2);
  await camera.advance(.24);
  camera.reply([{ ...water, x: water.x + 26 }], 'areas');
  assert.equal(camera.painted.length, 2);
  assert.ok(camera.painted[0].x < water.x + 20);
  camera.reply([{ ...water, x: water.x + 26 }]);
  await camera.advance(2.1);
  assert.deepEqual(camera.painted.map(box => box.label), ['agua_visivel']);
});

test('a água acompanha um movimento gradual que ultrapassa a janela do primeiro quadro', async () => {
  const camera = await videoMonitor();
  await camera.advance(0);
  camera.reply([water]);
  for (let step = 1; step <= 10; step++) {
    await camera.advance(step * .12, { shiftX: step * .012, light: 16 });
    assert.equal(camera.painted.length, 1, `quadro ${step}`);
    assert.ok(Math.abs(camera.painted[0].x - (water.x + step * .012 * 960)) < 12);
  }
});

test('uma resposta inconclusiva não rebaixa água já marcada antes de a observação expirar', async () => {
  const camera = await videoMonitor();
  const possible = { ...water, label: 'possivel_acumulo' };
  await camera.advance(0);
  camera.reply([water]);
  await camera.advance(.24);
  camera.reply([possible]);
  assert.deepEqual(camera.painted.map(box => box.label), ['agua_visivel']);
  await camera.advance(2.1);
  camera.reply([possible]);
  assert.deepEqual(camera.painted.map(box => box.label), ['possivel_acumulo']);
});

test('a câmera rejeita resultado anterior à troca de cena ou da resolução', async () => {
  const camera = await videoMonitor();
  await camera.advance(0);
  camera.reply([water]);
  await camera.advance(.24);
  await camera.advance(.36, { scene: 2 });
  assert.equal(camera.painted.length, 0);
  camera.reply([water, larva]);
  assert.equal(camera.painted.length, 0);
  await camera.advance(.48);
  camera.reply([water]);
  assert.equal(camera.painted.length, 1);
  camera.video.videoWidth = 720;
  camera.video.fire('resize');
  assert.equal(camera.painted.length, 0);
});

test('a resposta parcial de água não apaga uma larva recente da mesma cena', async () => {
  const camera = await videoMonitor();
  await camera.advance(0);
  camera.reply([water, larva]);
  await camera.advance(.24, { shiftX: .025 });
  camera.reply([water], 'areas');
  const displayed = camera.painted.find(box => box.label === 'larva');
  assert.ok(displayed);
  assert.ok(Math.abs(displayed.x - (larva.x + 24)) < 12, `posição da larva: ${displayed.x}`);
  await camera.advance(1.1, { shiftX: .025 });
  assert.deepEqual(camera.painted.map(box => box.label), ['agua_visivel']);
});

test('o fim da reprodução não dispara uma detecção estática no último quadro', async () => {
  const monitor = await videoMonitor({ recorded: true });
  await monitor.advance(1);
  monitor.reply([water, larva]);
  assert.equal(monitor.painted.length, 2);

  const lastRequest = monitor.request;
  await monitor.advance(1.2, { paused: true, ended: true });
  assert.equal(monitor.request, lastRequest);
  monitor.video.fire('ended');
  assert.equal(monitor.painted.length, 0);
  assert.equal(monitor.status, 'Reprodução concluída.');
  assert.equal(monitor.toggle.textContent, 'Iniciar detecção');
});

test('as caixas no vídeo acompanham o quadro analisado, desaparecem gradualmente e somem no corte', () => {
  const recordedBoxes = vm.runInNewContext(liveSource + '\n' + recordedSource + '\nrecordedBoxes;');
  function scene(shift = 0, kind = 0) {
    const luma = Uint8Array.from({ length: 96 * 72 }, (_, i) =>
      sceneLuma((i % 96) / 96 - shift, Math.floor(i / 96) / 72, 0, kind));
    return { luma, mean: luma.reduce((sum, value) => sum + value, 0) / luma.length };
  }
  const frame = { tempo_ms: 1000, scene: scene(), marcacoes: [
    { classe: 'larva', caixa: [.3, .4, .02, .03] },
    { classe: 'foco_larvas', caixa: [.29, .37, .12, .14] },
    { classe: 'agua_visivel', caixa: [.1, .2, .8, .5] },
  ] };
  const shifted = scene(.012);
  const marks = recordedBoxes(frame, 1200, shifted);
  assert.equal(marks.length, 3);
  assert.ok(Math.abs(marks[0].caixa[0] - .312) < .007);
  assert.equal(marks[0].opacity, .6);
  assert.equal(marks[2].opacity, 1);
  const later = recordedBoxes(frame, 1500, shifted);
  assert.equal(later.length, 2);
  assert.equal(later[0].opacity, .5);
  const moved = recordedBoxes(frame, 1100, scene(.044));
  assert.equal(moved.length, 1);
  assert.equal(moved[0].classe, 'agua_visivel');
  assert.equal(recordedBoxes(frame, 1550, shifted).length, 0);
  assert.equal(recordedBoxes(frame, 1100, scene(0, 1)).length, 0);
});

test('janelas adicionais fecham as lacunas entre as análises de água', () => {
  const { recordedScanPlan, recordedSampleTimes } = vm.runInNewContext(recordedSource +
    '\n({ recordedScanPlan, recordedSampleTimes });');
  for (const duration of [.015, 1.2, 1407 / 29.406, 231.87]) {
    const plan = recordedScanPlan(duration);
    const waterTimes = Array.from(plan.filter(window => window.mode === 'video'), window => window.time);
    assert.deepEqual(waterTimes, Array.from(recordedSampleTimes(duration), time => Math.round(time * 1000) / 1000));
    const times = Array.from(plan, window => Math.round(window.time * 1000));
    assert.ok(times[0] <= 400);
    assert.equal(times.at(-1), Math.round(Math.max(0, duration - .02) * 1000));
    assert.ok(times.slice(1).every((time, i) => time > times[i] && time - times[i] <= 401));
  }
  const missedInOldPlan = recordedScanPlan(47.848).find(window =>
    window.time >= 35.636 && window.time <= 35.769);
  assert.equal(missedInOldPlan?.mode, 'video_movimento');
});

test('a marcação de água mantém sua posição quando duas janelas de larvas se cruzam', () => {
  const { recordedBoxes, recordedPlaybackBoxes } = vm.runInNewContext(liveSource + '\n' + recordedSource +
    '\n({ recordedBoxes, recordedPlaybackBoxes });');
  const luma = Uint8Array.from({ length: 96 * 72 }, (_, i) => sceneLuma((i % 96) / 96, Math.floor(i / 96) / 72));
  const scene = { luma, mean: luma.reduce((sum, pixel) => sum + pixel, 0) / luma.length };
  const overview = { tempo_ms: 850, scene, marcacoes: [{ classe: 'agua_visivel', caixa: [.1, .2, .8, .5] }] };
  const motion = (tempo_ms, x) => ({
    tempo_ms, motionOnly: true, scene, marcacoes: [{ classe: 'larva', caixa: [x, .3, .02, .025] }],
  });
  const first = motion(800, .3);
  const sameLarva = motion(1200, .31);
  const otherLarva = motion(1200, .6);
  const analyze = (time, next) => recordedPlaybackBoxes([overview, first, next], time, scene);

  assert.deepEqual(analyze(1000, sameLarva)[0], recordedBoxes(overview, 1000, scene)[0]);
  assert.ok(Math.abs(analyze(1000, sameLarva)[1].caixa[0] - .305) < .003);
  assert.ok(Math.abs(analyze(1020, sameLarva)[1].caixa[0] - analyze(980, sameLarva)[1].caixa[0]) < .007);
  assert.equal(analyze(1000, otherLarva).length, 1);
  assert.ok(analyze(990, otherLarva)[1].opacity < analyze(955, otherLarva)[1].opacity);
  assert.ok(analyze(1010, otherLarva)[1].opacity < analyze(1045, otherLarva)[1].opacity);
});

test('um deslocamento brusco reduz a opacidade da larva durante a correção da posição', () => {
  const stabilize = vm.runInNewContext(recordedSource + '\nstabilizeRecordedLarvae;');
  const previous = new Map([['1000/0', [.29, .4, .02, .03]]]);
  const marks = [
    { classe: 'larva', track: '1000/0', caixa: [.32, .4, .02, .03], opacity: 1 },
    { classe: 'agua_visivel', track: '1000/1', caixa: [.1, .2, .8, .5], opacity: 1 },
  ];
  const stabilized = stabilize(marks, previous, 100);
  assert.ok(Math.abs(stabilized[0].caixa[0] - .31) < 1e-8);
  assert.ok(stabilized[0].opacity < 1);
  assert.equal(stabilized[1], marks[1]);
  assert.equal(stabilize(marks, previous, -200), marks);
});
