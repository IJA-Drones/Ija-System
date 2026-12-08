const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const liveSource = fs.readFileSync(path.join(__dirname, '../app/resources/larvascan/live.js'), 'utf8')
  .replace('export function createLiveMonitor', 'function createLiveMonitor');

const water = { label: 'agua_visivel', x: 250, y: 175, width: 210, height: 160, score: .8 };
const secondWater = { ...water, x: 590 };
const larva = { label: 'larva', x: 315, y: 260, width: 12, height: 22, score: .8, movimento: true };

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
                const value = image.scene === 0 ?
                  125 + image.light + 30 * Math.cos(95 * u + 43 * v) + 26 * Math.sin(73 * u - 79 * v) +
                    22 * Math.sin(53 * u + 37 * v) + 28 * Math.sin(16 * u + 31 * v) :
                  125 + 45 * Math.sin(39 * u + 14 * v) + 35 * Math.cos(69 * u - 37 * v);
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
