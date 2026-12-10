const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const workerPath = path.join(__dirname, '../app/resources/larvascan/detector-worker.js');
const workerSource = fs.readFileSync(workerPath, 'utf8')
  .replace(/^import .*?;\n/, '')
  .replaceAll('import.meta.url', '"https://example.test/detector-worker.js"');
const label = 'agua_visivel';
const bounds = { x: 0, y: 0, width: 3840, height: 2160 };

function createWorker(infer, { slowWater = false } = {}) {
  const messages = [];
  const self = { postMessage: message => messages.push(structuredClone(message)) };
  const sandbox = {
    self, infer, URL, console,
    performance: { now: () => slowWater ? 1000 * messages.length : 0 },
    OffscreenCanvas: class { getContext() { return {}; } },
    ort: { env: { wasm: {} } },
  };
  vm.runInNewContext(workerSource + `
    Object.values(stages).forEach(stage => { stage.session = true; });
    detect = (bitmap, region, stage) => infer(Object.keys(stages).find(key => stages[key] === stage), region, bitmap);
    hasVisibleSurface = (_bitmap, box) => box.smooth !== false;
    larvaMotion.filter = (_bitmap, boxes) => ({ boxes });
  `, sandbox);
  return async ({ id, geracao = 0, detalhe = false, buscarLarvas = true }) => {
    messages.length = 0;
    const bitmap = { id, width: bounds.width, height: bounds.height, close() {} };
    await self.onmessage({ data: { type: 'frame', id, bitmap, tempoVideo: id / 5, geracao, detalhe, buscarLarvas } });
    const result = messages.find(message => message.type === 'result');
    assert.ok(result);
    return result;
  };
}

test('o modo ao vivo alterna busca focada e varredura geral mesmo com orçamento para um único recorte', async () => {
  const mistakenWater = { label, x: 20, y: 30, width: 145, height: 200, score: .8 };
  const larva = { label: 'larva', x: 3500, y: 1900, width: 18, height: 34, score: .7 };
  const visited = [];
  const frame = createWorker((stage, region) => {
    if (stage === 'areas') return [mistakenWater];
    if (stage !== 'larvas') return [];
    visited.push(structuredClone(region));
    return larva.x >= region.x && larva.x <= region.x + region.width &&
      larva.y >= region.y && larva.y <= region.y + region.height ? [larva] : [];
  }, { slowWater: true });

  const first = await frame({ id: 1 });
  assert.equal(first.tiles, 1);
  assert.equal(first.coverage, 1);
  let found = false;
  for (let index = 2; index <= 2 * first.totalTiles - 1; index++) {
    const result = await frame({ id: index });
    assert.equal(result.tiles, 1);
    assert.equal(result.coverage, Math.ceil(index / 2));
    found ||= result.boxes.some(box => box.label === 'larva');
  }
  assert.ok(found);
  assert.equal(new Set(visited.map(tile => JSON.stringify(tile))).size, first.totalTiles + 1);
  for (const x of [0, 380, 960, 1920, 2880, bounds.width - 1]) {
    for (const y of [0, 400, 960, 1320, bounds.height - 1]) {
      assert.ok(visited.some(tile => x >= tile.x && x < tile.x + tile.width &&
        y >= tile.y && y < tile.y + tile.height));
    }
  }
  const afterSeek = await frame({ id: 90, geracao: 1 });
  assert.equal(afterSeek.coverage, 1);
  assert.deepEqual(visited.at(-1), visited[0]);
});

test('o recorte ampliado recupera água sem depender da busca por larvas', async () => {
  const accumulation = { label: 'possivel_acumulo', x: 120, y: 80, width: 500, height: 350, score: .70 };
  const water = { label, x: 1120, y: 950, width: 250, height: 190, score: .68 };
  const foliage = { label, x: 1480, y: 750, width: 650, height: 530, score: .8, smooth: false };
  const frame = createWorker((stage, region) => {
    if (stage === 'areas') return [accumulation];
    if (stage === 'areasAproximacao' && region.x > 0) return [water, foliage];
    if (stage === 'areasAproximacao') return [{ ...water, score: .31 }];
    return [];
  });
  const off = await frame({ id: 1, buscarLarvas: false });
  const on = await frame({ id: 2, buscarLarvas: true, detalhe: true });
  assert.deepEqual(on.boxes, [accumulation, water]);
  assert.deepEqual(off.boxes, on.boxes);
  assert.equal(on.coverage, on.totalTiles);
});

test('revisitar uma larva em movimento concede no máximo dois quadros seguidos fora da grade', async () => {
  const water = { label, x: 160, y: 140, width: 190, height: 200, score: .76 };
  const larva = { label: 'larva', x: 240, y: 220, width: 18, height: 32, score: .7 };
  const frame = createWorker((stage, region) => {
    if (stage === 'areas') return [water];
    return stage === 'larvas' && region.width < 300 ? [larva] : [];
  }, { slowWater: true });

  const results = [];
  for (let id = 1; id <= 4; id++) results.push(await frame({ id }));

  assert.deepEqual(results.map(result => result.coverage), [1, 1, 1, 2]);
  assert.deepEqual(results.map(result => result.boxes.some(box => box.label === 'larva')), [false, true, true, false]);
});

test('um quadro intermediário confirma movimento sem transformar sujeira parada em larva', () => {
  class MotionCanvas {
    constructor(width, height) { this.width = width; this.height = height; }
    getContext() {
      return {
        drawImage: bitmap => { this.pixels = bitmap.pixels; },
        getImageData: () => ({ data: this.pixels }),
      };
    }
  }
  const sandbox = { self: {}, URL, OffscreenCanvas: MotionCanvas, ort: { env: { wasm: {} } } };
  vm.runInNewContext(workerSource + '\nself.motion = createLarvaMotion();', sandbox);
  const width = 360;
  const height = 240;
  function sample(dx, dy, angle) {
    const pixels = new Uint8ClampedArray(width * height * 4);
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const u = x - dx;
        const v = y - dy;
        const noise = ((u * 73 + v * 107 + u * v * 17) ^ ((u + 397) * (v + 971))) & 31;
        let light = 168 + noise + 11 * Math.cos(u * .072) + 10 * Math.sin(v * .081);
        if ((u - 105) ** 2 / 55 + (v - 105) ** 2 / 140 < 1) light = 57;
        const along = (u - 205) * Math.cos(angle) + (v - 115) * Math.sin(angle);
        const across = -(u - 205) * Math.sin(angle) + (v - 115) * Math.cos(angle);
        if (along ** 2 / 208 + across ** 2 / 8 < 1) light = 55;
        const index = (y * width + x) * 4;
        pixels.fill(light, index, index + 3);
        pixels[index + 3] = 255;
      }
    }
    return { width, height, pixels };
  }
  const dirt = { label: 'larva', x: 102, y: 85, width: 23, height: 30 };
  const larva = { label: 'larva', x: 195, y: 93, width: 37, height: 33 };
  const earlier = { bitmap: sample(0, 0, 0), tempoVideo: .84, geracao: 4 };
  const current = sample(8, -5, 1.3);
  const { motion } = sandbox.self;
  const missing = motion.filter(current, [dirt, larva], 1, 3, earlier);
  assert.equal(missing.hasReference, false);
  const recovered = motion.filter(current, [dirt, larva], 1, 4, earlier);
  assert.equal(recovered.compared, 2);
  assert.deepEqual(structuredClone(recovered.boxes), [{ ...larva, movimento: true }]);
  const expired = motion.filter(current, [dirt, larva], 3, 4, earlier);
  assert.equal(expired.hasReference, false);
});
