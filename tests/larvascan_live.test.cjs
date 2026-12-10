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

async function cameraMonitor() {
  let nextAnimation;
  let worker;
  const elements = new Map();
  const painted = [];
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
    srcObject: {}, shiftX: 0, light: 0, scene: 0,
  });
  const sandbox = {
    devicePixelRatio: 1,
    HTMLMediaElement: { HAVE_CURRENT_DATA: 2 },
    document: {
      getElementById: element,
      createElement: () => ({ getContext() {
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
    fetch: async () => ({ ok: true, json: async () => ({ areas: true, runtime: true, larvas: true }) }),
    Worker: class {
      constructor() { worker = this; }
      addEventListener() {}
      postMessage(message) { if (message.type === 'frame') this.frame = message; }
      terminate() {}
    },
    createImageBitmap: async (source, options) => ({
      shiftX: source.shiftX, scene: source.scene, light: source.light,
      width: options?.resizeWidth ?? source.videoWidth, height: options?.resizeHeight ?? source.videoHeight,
      close() {},
    }),
    requestAnimationFrame(callback) { nextAnimation = callback; return 1; },
    cancelAnimationFrame() {},
  };
  const createLiveMonitor = vm.runInNewContext(liveSource + '\ncreateLiveMonitor;', sandbox);
  createLiveMonitor(video, {}).show();
  element('live-toggle').fire('click');
  await new Promise(setImmediate);
  worker.onmessage({ data: { type: 'ready' } });

  return {
    video, painted,
    async advance(time, changes) {
      Object.assign(video, changes, { currentTime: time });
      nextAnimation(Math.round(time * 1000) + 1);
      await new Promise(setImmediate);
    },
    reply(boxes, type = 'result') {
      const { id, bitmap } = worker.frame;
      worker.onmessage({ data: { type, id, boxes, width: bitmap.width, height: bitmap.height } });
    },
  };
}

test('a câmera conserva duas áreas de água quando a inferência seguinte omite uma delas', async () => {
  const camera = await cameraMonitor();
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
  const camera = await cameraMonitor();
  await camera.advance(0);
  camera.reply([water]);
  for (let step = 1; step <= 10; step++) {
    await camera.advance(step * .12, { shiftX: step * .012, light: 16 });
    assert.equal(camera.painted.length, 1, `quadro ${step}`);
    assert.ok(Math.abs(camera.painted[0].x - (water.x + step * .012 * 960)) < 12);
  }
});

test('uma resposta inconclusiva não rebaixa água já marcada antes de a observação expirar', async () => {
  const camera = await cameraMonitor();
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
  const camera = await cameraMonitor();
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
  const camera = await cameraMonitor();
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
