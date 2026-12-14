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

function createWorker(infer, { slowWater = false, recordedAnchor, coloredFragment } = {}) {
  const messages = [];
  const self = { postMessage: message => messages.push(structuredClone(message)) };
  const sandbox = {
    self, infer, recordedAnchor, coloredFragment, URL, console, setTimeout,
    performance: { now: () => slowWater ? 1000 * messages.length : 0 },
    OffscreenCanvas: class {
      constructor(width, height) { this.width = width; this.height = height; }
      getContext() {
        return { drawImage() {}, getImageData: () => ({ data: new Uint8ClampedArray(this.width * this.height * 4) }) };
      }
    },
    ort: { env: { wasm: {} } },
  };
  vm.runInNewContext(workerSource + `
    Object.values(stages).forEach(stage => { stage.session = true; });
    detect = (bitmap, region, stage, score) => infer(Object.keys(stages).find(key => stages[key] === stage), region, bitmap, score);
    hasVisibleSurface = (_bitmap, box) => box.smooth !== false;
    if (coloredFragment) hasBrightColoredFragment = (_bitmap, box) => coloredFragment(box);
    larvaMotion.filter = (_bitmap, boxes) => ({ boxes });
    if (recordedAnchor) {
      larvaMotion.prepare = (bitmap, time) => ({ frame: { id: bitmap.id, time }, references: [] });
      movingTiles = frame => frame.id === 1 ? [recordedAnchor] : [];
    }
  `, sandbox);
  return async ({ id, geracao = 0, detalhe = false, buscarLarvas = true, review = false, cancelReview = false }) => {
    messages.length = 0;
    let closed = 0;
    const bitmap = { id, width: bounds.width, height: bounds.height, close() { closed++; } };
    await self.onmessage({ data: {
      type: 'frame', id, bitmap, tempoVideo: id / 5, geracao, detalhe, buscarLarvas, videoGravado: Boolean(recordedAnchor),
      revisaoAutomatica: review ? { larvas: id === 1, grupo: true, agua: false } : undefined,
    } });
    const result = messages.find(message => message.type === 'result');
    assert.ok(result);
    if (review) {
      assert.equal(closed, result.reviewReason ? 0 : 1);
      if (result.reviewReason) {
        const inspecting = self.onmessage({ data: { type: 'review', id } });
        if (cancelReview) {
          await self.onmessage({ data: { type: 'cancel-review', id } });
        }
        await inspecting;
        assert.equal(closed, 1);
      }
      return { result, early: messages.find(message => message.type === 'larvae'),
        inspected: messages.find(message => message.type === 'review-result') };
    }
    return result;
  };
}

test('a pausa por um alvo também busca no quadro inteiro e reconta sem duplicatas', async () => {
  const moving = { label: 'larva', x: 350, y: 310, width: 24, height: 26, score: .7, movimento: true };
  const movingSmall = { ...moving, x: 356, y: 315, width: 9, height: 14, score: .5 };
  const otherLarvae = [{ ...moving, x: 396 }, { ...moving, x: 420 }];
  const distant = { ...moving, x: 3620, y: 1980 };
  const dirt = { ...moving, x: 437, movimento: false };
  const water = { label, x: 200, y: 200, width: 450, height: 400, score: .8 };
  const frame = createWorker((stage, region, bitmap, score) => {
    if (stage === 'areas') return [water];
    if (stage !== 'larvas') return [];
    const boxes = bitmap.id === 1 ? [moving, movingSmall, dirt] : [moving, movingSmall, ...otherLarvae, dirt];
    if (bitmap.id === 1 && score <= distant.score) boxes.push(distant);
    return boxes.filter(box => box.x >= region.x && box.x < region.x + region.width &&
      box.y >= region.y && box.y < region.y + region.height);
  }, { recordedAnchor: { x: 290, y: 260, width: 230, height: 230 } });

  const one = await frame({ id: 1, review: true });
  assert.equal(one.result.reviewReason, 'larva');
  assert.equal(one.result.boxes.some(box => box.x === distant.x), false);
  assert.equal(one.inspected.count, 2);
  assert.ok(one.inspected.boxes.some(box => box.x === distant.x));
  const crowd = await frame({ id: 2, review: true });
  assert.equal(crowd.result.reviewReason, 'grupo');
  assert.equal(crowd.inspected.count, 3);
  assert.ok(crowd.inspected.coverage >= crowd.result.totalTiles);

  const skipped = await frame({ id: 1, geracao: 1, review: true, cancelReview: true });
  assert.deepEqual(skipped.inspected, { type: 'review-result', id: 1, cancelled: true });
});

test('o vídeo descarta fragmento colorido antes de publicar a marcação inicial', async () => {
  const moving = { label: 'larva', x: 350, y: 310, width: 24, height: 26, score: .6, movimento: true };
  const fragment = { ...moving, x: 430, score: .9 };
  const water = { label, x: 200, y: 200, width: 450, height: 400, score: .8 };
  const frame = createWorker(stage => stage === 'larvas' ? [fragment, moving] : [water], {
    recordedAnchor: { x: 290, y: 260, width: 230, height: 230 },
    coloredFragment: box => box.x === fragment.x,
  });

  const { early, result, inspected } = await frame({ id: 1, review: true });
  assert.equal(result.reviewReason, 'larva');
  for (const report of [early, result, inspected]) {
    assert.deepEqual(report.boxes.filter(box => box.label === 'larva'), [moving]);
  }
});

test('a triagem de sujeira descarta água lisa, uma borda e partículas isoladas', () => {
  let rgba;
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class {
      getContext() { return { drawImage() {}, getImageData: () => ({ data: rgba }) }; }
    }, ort: { env: { wasm: {} } },
  };
  const hasDenseDebris = vm.runInNewContext(workerSource + '\nhasDenseDebris;', sandbox);
  const water = { label, x: 20, y: 20, width: 280, height: 210, score: .8 };
  function surface(levelAt) {
    rgba = Uint8Array.from({ length: 96 ** 2 * 4 }, (_, index) => {
      const pixel = Math.floor(index / 4);
      return levelAt(pixel % 96, Math.floor(pixel / 96));
    });
    return hasDenseDebris({}, water);
  }
  assert.equal(surface(() => 140), false);
  assert.equal(surface((x, y) => x + y < 100 ? 180 : 72), false);
  assert.equal(surface((x, y) => x < 25 && y < 25 && x % 8 < 3 && y % 8 < 3 ? 65 : 140), false);
  assert.equal(surface((x, y) => x % 8 < 3 && y % 8 < 3 ? 65 : 140), true);
});

test('a nitidez realça a borda sem alterar tons planos ou o preenchimento do recorte', () => {
  const { pixels, plane, inputSize, sharpenCrop } = vm.runInNewContext(
    workerSource + '\n({ pixels, plane, inputSize, sharpenCrop });', {
      self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
    },
  );
  const width = 16;
  const height = 12;
  const read = (x, y) => [0, 1, 2].map(channel => pixels[channel * plane + y * inputSize + x]);
  pixels.fill(114);
  for (let channel = 0; channel < 3; channel++) {
    for (let y = 0; y < height; y++) {
      const start = channel * plane + y * inputSize;
      pixels.fill(65 + channel * 5, start, start + 8);
      pixels.fill(170 + channel * 5, start + 8, start + width);
    }
  }

  sharpenCrop(width, height, 3);

  assert.deepEqual(read(4, 6), [65, 70, 75]);
  assert.deepEqual(read(11, 6), [170, 175, 180]);
  assert.ok(read(7, 6)[0] < 65 && read(7, 6)[0] >= 53);
  assert.ok(read(8, 6)[0] > 170 && read(8, 6)[0] <= 182);
  assert.equal(read(8, 6)[2] - read(8, 6)[0], 10);
  assert.deepEqual(read(width, 6), [114, 114, 114]);
});

test('a revisão descarta detrito claro e colorido sem descartar um corpo escuro no mesmo fundo', () => {
  let rgba;
  const filter = vm.runInNewContext(workerSource + `
    crossesStrongSurfaceBoundary = frame => frame.boundary;
    hasBrightColoredFragment;
  `, {
    self: {}, URL, OffscreenCanvas: class {
      getContext() { return { drawImage() {}, getImageData: () => ({ data: rgba }) }; }
    }, ort: { env: { wasm: {} } },
  });
  const bitmap = { width: 100, height: 100 };
  const box = { x: 30, y: 30, width: 32, height: 32 };
  const colorFrame = (interior, radius = 14) => Uint8ClampedArray.from({ length: 96 ** 2 * 4 }, (_, index) => {
    const position = Math.floor(index / 4);
    const x = position % 96, y = Math.floor(position / 96);
    const color = Math.hypot(x - 48, y - 48) < radius ? interior : [50, 100, 150, 255];
    return color[index % 4];
  });

  rgba = colorFrame([110, 165, 140, 255]);
  assert.equal(filter(bitmap, box), true);
  rgba = colorFrame([101, 141, 113, 255], 8);
  assert.equal(filter(bitmap, box), true);
  const border = { width: 100, height: 100, boundary: true };
  rgba = colorFrame([192, 187, 175, 255], 9);
  assert.equal(filter(bitmap, box, { ...border, boundary: false }), false);
  assert.equal(filter(bitmap, box, border), true);
  rgba = colorFrame([19, 38, 61, 255]);
  assert.equal(filter(bitmap, box, border), false);
});

test('uma revisão inconclusiva pode buscar outro quadro até cinco segundos e reaproveitar seu resultado', async () => {
  const messages = [];
  const makeBitmap = id => ({ id, closed: 0, close() { this.closed++; } });
  const original = makeBitmap('original');
  const target = makeBitmap('target');
  const outside = makeBitmap('outside');
  const witness = makeBitmap('witness');
  const self = { postMessage: message => messages.push(structuredClone(message)) };
  vm.runInNewContext(workerSource + `
    reviewFrame = { bitmap: original, data: { id: 8, tempoVideo: 10 }, full: bounds, reason: 'movimento' };
    larvaMotion.prepareSkipped = () => ({ recovered: [], reviewAligned: [{shift:{error:2}},{shift:{error:2}}] });
    findAreas = async () => ({ areas: [{ ...bounds, label: 'agua_visivel', score: .7 }] });
    inspectPausedFrame = async (review, frame) => {
      const count = frame.bitmap.id === 'target' ? 1 : 0;
      return { type: 'review-result', id: review.id, width: bounds.width, height: bounds.height,
        boxes: count ? [{ label: 'larva', x: 100, y: 100, width: 22, height: 30 }] : [],
        count, movimento: { hasReference: Boolean(count), candidates: count } };
    };
  `, {
    original, bounds, self, console, URL, setTimeout, clearTimeout,
    OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  });

  const pending = self.onmessage({ data: { type: 'review', id: 8, expand: true } });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(messages, [{ type: 'review-expand', id: 8 }]);
  await self.onmessage({ data: { type: 'review-neighbors', id: 8, neighbors: [
    { bitmap: outside, inspect: true, time: 15.1, referenceFor: 15.1 },
    { bitmap: target, inspect: true, time: 5.2, referenceFor: 5.2 },
    { bitmap: witness, time: 5.3, referenceFor: 5.2 },
    { bitmap: witness, time: 5.3, referenceFor: 15.1 },
  ] } });
  await pending;

  const result = messages.at(-1);
  assert.equal(result.reviewTime, 5.2);
  assert.deepEqual(result.reviewedFrames.map(frame => [frame.time, frame.count]), [[10, 0], [5.2, 1]]);
  assert.ok([original, target, outside, witness].every(bitmap => bitmap.closed === 1));
});

test('só abre revisão na âncora recapturada que tem um recorte corroborado', async () => {
  const messages = [];
  const makeBitmap = id => ({ id, width: bounds.width, height: bounds.height, closed: 0, close() { this.closed++; } });
  const first = makeBitmap('first');
  const second = makeBitmap('second');
  const shared = makeBitmap('shared');
  const later = makeBitmap('later');
  const self = { postMessage: message => messages.push(structuredClone(message)) };
  vm.runInNewContext(workerSource + `
    stages.larvas.session = true;
    larvaMotion.prepareSkipped = (bitmap, time, generation, references) => ({
      frame: { time }, references, aligned: references.map(old => ({ old, shift: { error: 2 } })),
    });
    findAreas = async () => ({ areas: [{ ...bounds, label: 'agua_visivel', score: .7 }] });
    proposeSubtleWaterMotion = async () => [{ score: .3 }];
    stabilizeReviewReferences = sample => sample.aligned;
    recoverReviewLarvae = (bitmap, boxes, sample) => bitmap === second && sample.requirePixelChange &&
      sample.reviewAligned.some(({ old }) => old.time > sample.frame.time) ? boxes : [];
    hasBrightColoredFragment = () => false;
    inspectPausedFrame = async (review, frame) => {
      if (!frame.data.videoGravado || !frame.data.revisaoAutomatica) throw new Error('Revisão automática ausente');
      return { type: 'review-result', id: review.id, boxes: [], count: 0 };
    };
  `, {
    second, bounds, self, console, URL, setTimeout, clearTimeout,
    OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  });

  await self.onmessage({ data: { type: 'gap', id: 9, geracao: 1, frames: [
    { bitmap: first, inspect: true, time: 5, referenceFor: 5 },
    { bitmap: shared, time: 4.86, referenceFor: 5 },
    { bitmap: second, inspect: true, time: 5.15, referenceFor: 5.15 },
    { bitmap: shared, time: 4.86, referenceFor: 5.15 },
    { bitmap: later, time: 5.25, referenceFor: 5.15 },
  ] } });

  assert.equal(messages.at(-1).recapturedTime, 5.15);
  assert.equal(messages.at(-1).reviewReason, 'movimento');
  assert.ok(messages.at(-1).boxes.every(box => box.label === 'agua_visivel'));
  assert.deepEqual([first.closed, shared.closed, later.closed, second.closed], [1, 1, 1, 0]);
  await self.onmessage({ data: { type: 'review', id: 9 } });
  assert.equal(messages.at(-1).count, 0);
  assert.equal(second.closed, 1);
});

test('a segunda leitura envia até seis instantes distintos em ordem e recebe a classe da região', async () => {
  const texts = [], requests = [], sheets = [];
  const { approved, second, assessments, missing } = await vm.runInNewContext(workerSource + `
    secondLook = { url: '/larvascan/openai', csrf: 'teste' };
    const review = { id: 10 };
    const frame = { time: 10, width: 48, height: 48, gray: new Uint8Array(48 * 48) };
    const references = [10.2, 9.6, 9.4, 9.8, 10.1, 10.1001, 11.75, 10.4].map(time => ({
      old: { ...frame, time }, shift: { dx: 0, dy: 0, brightness: 0 },
    }));
    const proposals = [{ box: { score: .4 }, rect: { left: 12, top: 14, right: 24, bottom: 26 }, references }];
    (async () => {
      const single = { id: 11 };
      await askSecondLook(single, frame, [{ ...proposals[0], references: [] }]);
      return { approved: (await askSecondLook(review, frame, proposals)).length,
        second: (await askSecondLook(review, frame, proposals)).length,
        assessments: review.secondLookAssessments, missing: single.secondLookStatus };
    })();
  `, {
    console, URL, AbortController, setTimeout, clearTimeout, btoa,
    self: { postMessage() {} }, ort: { env: { wasm: {} } },
    fetch: async (_url, options) => {
      requests.push(JSON.parse(options.body));
      return { ok: true, json: async () => ({ regioes: [], avaliacoes: [{ regiao: 1, classe: 'detrito' }] }) };
    },
    OffscreenCanvas: class {
      constructor(width, height) { this.width = width; this.height = height; }
      getContext() {
        return { fillRect() {}, drawImage() {}, putImageData() {}, strokeRect() {},
          fillText(...args) { texts.push(args); },
          createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }) };
      }
      async convertToBlob() {
        sheets.push([this.width, this.height]);
        return { arrayBuffer: async () => new Uint8Array([1]).buffer };
      }
    },
  });

  assert.equal(approved, 0);
  assert.equal(second, 0);
  assert.equal(missing, 'sem_quadros');
  assert.deepEqual(assessments, [{ regiao: 1, classe: 'detrito' }]);
  assert.deepEqual(sheets, [[480, 344]]);
  assert.deepEqual(texts, [['Região 1', 8, 16], ['-400 ms', 8, 37], ['-200 ms', 168, 37], ['0 ms', 328, 37],
    ['100 ms', 8, 197], ['200 ms', 168, 197], ['400 ms', 328, 197]]);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].formato, 'sequencia');
  assert.equal(requests[0].quadros.length, 1);
});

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

test('um recorte revisitado precisa comprovar o movimento no novo quadro', async () => {
  const larva = { label: 'larva', x: 1945, y: 1060, width: 18, height: 26, score: .18 };
  const region = { x: 1770, y: 900, width: 320, height: 320 };
  const anchor = { x: 1938, y: 1055, width: 35, height: 35 };
  const scores = [];
  const frame = createWorker((stage, tile, bitmap, score) => {
    if (stage !== 'larvas' || tile.x !== region.x || tile.y !== region.y) return [];
    scores.push({ frame: bitmap.id, score });
    return larva.score >= score ? [larva] : [];
  }, { recordedAnchor: { ...region, anchor } });

  const first = await frame({ id: 1 });
  assert.ok(first.boxes.some(box => box.label === 'larva'));
  const next = await frame({ id: 2 });
  assert.ok(scores.some(item => item.frame === 2 && item.score > larva.score));
  assert.ok(next.boxes.every(box => box.label !== 'larva'));
});

test('compensa a aproximação da câmera sem incluir pixels fora do quadro anterior', () => {
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  };
  const compensateZoom = vm.runInNewContext(workerSource + '\ncompensateZoom;', sandbox);
  const width = 360, height = 240;
  const centerX = (width - 1) / 2, centerY = (height - 1) / 2;
  function flatScene(scale = 1, dx = 0, dy = 0) {
    return Uint8Array.from({ length: width * height }, (_, index) => {
      const x = (index % width - centerX - dx) / scale;
      const y = (Math.floor(index / width) - centerY - dy) / scale;
      return 117 + 35 * Math.sin(x / 17 + y / 31) + 28 * Math.cos(y / 12 - x / 37) +
        26 * Math.sin((2 * y + x) / 23) + 11 * Math.cos(x * y / 1400);
    });
  }
  const frame = { width, height, gray: flatScene() };
  const references = [
    { gray: flatScene(1.10, 4, -3) },
    { gray: flatScene(1.06, 2, -1) },
  ];
  const sample = { frame, references, aligned: [] };
  compensateZoom(sample);

  assert.equal(sample.aligned.length, 2);
  for (const { old } of sample.aligned) {
    assert.ok(old.valid.left > 0 && old.valid.right < width);
    assert.ok(old.valid.top > 0 && old.valid.bottom < height);
    assert.equal(old.gray[0], 0);
    for (const [x, y] of [[50, 60], [150, 120], [260, 100], [300, 170]]) {
      const pixel = y * width + x;
      assert.ok(Math.abs(old.gray[pixel] - frame.gray[pixel]) <= 3);
    }
  }
});

test('o vídeo descarta uma transição de reflexo e preserva um corpo escuro na mesma região', () => {
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  };
  const onReflectionEdge = vm.runInNewContext(workerSource + '\nonReflectionEdge;', sandbox);
  const width = 100;
  const height = 80;
  const gray = Uint8Array.from({ length: width * height }, (_, index) => index % width < 50 ? 157 : 99);
  const rect = { left: 38, top: 32, right: 62, bottom: 47 };
  assert.equal(onReflectionEdge({ width, height, gray }, rect), true);
  for (let y = 37; y < 41; y++) gray.fill(64, y * width + 45, y * width + 59);
  assert.equal(onReflectionEdge({ width, height, gray }, rect), false);

  const diagonal = Uint8Array.from({ length: width * height }, (_, index) =>
    index % width + Math.floor(index / width) > 90 ? 163 : 98);
  for (let y = 38; y < 42; y++) diagonal.fill(50, y * width + 48, y * width + 53);
  assert.equal(onReflectionEdge({ width, height, gray: diagonal },
    { left: 46, top: 36, right: 54, bottom: 44 }), true);
});

test('a trajetória exige quadros distintos, deslocamento coerente e mudança local', () => {
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  };
  const followsTrajectory = vm.runInNewContext(workerSource + '\nhasConsistentTrajectory;', sandbox);
  const first = { time: .72, dx: 10, dy: -18, pixelChange: true };
  const second = { time: .86, dx: 9, dy: -20, pixelChange: false };
  assert.equal(followsTrajectory([first, second]), true);
  assert.equal(followsTrajectory([first, { ...second, time: .75 }]), false);
  assert.equal(followsTrajectory([first, { ...second, dx: -9, dy: 20 }]), false);
  assert.equal(followsTrajectory([{ ...first, pixelChange: false }, second]), false);
});

test('a recuperação avançada exige mudança local nos quadros que sustentam a flexão', () => {
  const recover = vm.runInNewContext(workerSource + `
    const shape = { x: 50, y: 50, area: 40, length: 8, aspect: .2, angle: 0 };
    contour = (gray, width, rect, shift, previous) => previous ? { ...shape, x: gray.x } : shape;
    compareWithScene = (frame, old) => ({ shift: { error: old.error }, patch: old });
    hasLocalChange = (frame, gray, rect, old) => old.changed;
    contourChanged = (current, previous) => previous.x > 50;
    hasNarrowContrastTrack = hasDarkBodyContrast = () => true;
    onReflectionEdge = hasSpecularHighlight = hasStationaryOutline =
      touchesConnectedBoundary = followsRigidBackground = hasLongAxisTurn = () => false;

    changed => {
      const frame = { width: 100, height: 100, time: 1 };
      const box = { label: 'larva', x: 40, y: 40, width: 20, height: 20, score: .32, secondaryAgreement: true };
      const aligned = [
        { time: .90, gray: { x: 56 }, error: 5, changed },
        { time: 1.14, gray: { x: 46 }, error: 5, changed: false },
        { time: 1.3, gray: { x: 55 }, error: 8, changed: true },
      ].map(old => ({ old, shift: {} }));
      return recoverReviewLarvae(frame, [box], { frame, aligned }, [], true);
    };
  `, { self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } } });

  assert.equal(recover(false).length, 0);
  assert.equal(recover(true).length, 1);
});

test('o brilho pontual em água escura não vira evidência do corpo', () => {
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  };
  const hasSpecularHighlight = vm.runInNewContext(workerSource + '\nhasSpecularHighlight;', sandbox);
  const width = 24, height = 20;
  const rect = { left: 3, top: 3, right: 21, bottom: 17 };
  const gray = new Uint8Array(width * height).fill(68);
  for (let y = 7; y < 12; y++) gray.fill(225, y * width + 10, y * width + 17);
  assert.equal(hasSpecularHighlight({ width, height, gray }, rect), true);
  gray.fill(185);
  for (let y = 7; y < 12; y++) gray.fill(95, y * width + 10, y * width + 17);
  assert.equal(hasSpecularHighlight({ width, height, gray }, rect), false);
});

test('a flexão do corpo e sua passagem deixam evidências em instantes diferentes', () => {
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  };
  const hasRecoveredFlex = vm.runInNewContext(workerSource + '\nhasRecoveredFlex;', sandbox);
  const moving = { time: .864, recovered: true, error: 3.4, pixelChange: true };
  const first = { time: 1.10, recovered: true, dx: 24, dy: -30 };
  const second = { time: 1.14, recovered: true, dx: 53, dy: -59 };
  assert.equal(hasRecoveredFlex([moving], [first, second], 1), true);
  assert.equal(hasRecoveredFlex([moving], [first, { ...second, time: 1.11 }], 1), false);
  assert.equal(hasRecoveredFlex([moving], [first, { ...second, dy: 59 }], 1), false);
  assert.equal(hasRecoveredFlex([{ ...moving, time: 1.06 }], [first, second], 1), false);
});

test('o pente-fino recupera um deslocamento da câmera que excede a busca normal', () => {
  const sandbox = {
    self: {}, URL, OffscreenCanvas: class { getContext() { return {}; } }, ort: { env: { wasm: {} } },
  };
  const alignShakenFrame = vm.runInNewContext(workerSource + '\nalignShakenFrame;', sandbox);
  const width = 1440, height = 810;
  function background(dx = 0, dy = 0) {
    return Uint8Array.from({ length: width * height }, (_, index) => {
      const x = index % width - dx, y = Math.floor(index / width) - dy;
      return 128 + 27 * Math.sin((x + y * .61) / 17) + 24 * Math.cos((x - y * 1.2) / 29) +
        30 * Math.sin(x * y / 9400);
    });
  }
  const frame = { width, height, gray: background() };
  const shift = alignShakenFrame(frame, { gray: background(92, -32) });
  assert.ok(shift);
  assert.equal(shift.dx, 92);
  assert.equal(shift.dy, -32);
  assert.equal(alignShakenFrame({ ...frame, gray: new Uint8Array(width * height) }, { gray: background() }), null);
});

test('o vídeo gravado descarta deslocamento e rotação rígidos e exige mudança de contorno', () => {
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
  vm.runInNewContext(workerSource + '\nObject.assign(self, { motion: createLarvaMotion(), alignScene });', sandbox);
  const width = 360;
  const height = 240;
  function sample(dx, dy, angle, bend = 0, drift = 0, larvaY = 115) {
    const pixels = new Uint8ClampedArray(width * height * 4);
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const u = x - dx;
        const v = y - dy;
        const noise = ((u * 73 + v * 107 + u * v * 17) ^ ((u + 397) * (v + 971))) & 31;
        let light = 168 + noise + 11 * Math.cos(u * .072) + 10 * Math.sin(v * .081);
        if ((u - 105) ** 2 / 55 + (v - 105) ** 2 / 140 < 1) light = 57;
        const along = (u - 205 - drift) * Math.cos(angle) + (v - larvaY) * Math.sin(angle);
        const across = -(u - 205 - drift) * Math.sin(angle) + (v - larvaY) * Math.cos(angle) -
          bend * (along ** 2 / 208 - .35);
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
  const current = sample(8, -5, 1.3, 0, 4);
  const { motion } = sandbox.self;
  const missing = motion.filter(current, [dirt, larva], 1, 3, earlier);
  assert.equal(missing.hasReference, false);
  const recovered = motion.filter(current, [dirt, larva], 1, 4, earlier);
  assert.equal(recovered.compared, 2);
  assert.deepEqual(structuredClone(recovered.boxes), [{ ...larva, movimento: true }]);
  const expired = motion.filter(current, [dirt, larva], 3, 4, earlier);
  assert.equal(expired.hasReference, false);

  motion.reset();
  motion.filter(sample(0, 0, 0), [], .68, 4);
  const rigid = motion.filter(current, [dirt, larva], 1, 4, earlier, true);
  assert.equal(rigid.compared, 2);
  assert.equal(rigid.boxes.length, 0);

  motion.reset();
  motion.filter(sample(0, 0, 0), [], .68, 4);
  const flexed = motion.filter(sample(8, -5, 1.3, 18), [dirt, larva], 1, 4, earlier, true);
  assert.deepEqual(structuredClone(flexed.boxes), [{ ...larva, movimento: true }]);

  const edgeLarva = { ...larva, y: 6 };
  const edgeReference = { ...earlier, bitmap: sample(0, 0, 0, 0, 0, 23) };
  const { alignScene } = sandbox.self;
  for (const bend of [0, 18]) {
    motion.reset();
    motion.prepare(edgeReference.bitmap, .68, 4);
    const nearEdge = sample(8, -5, 1.3, bend, 0, 23);
    const prepared = motion.prepare(nearEdge, 1, 4, edgeReference);
    prepared.aligned = alignScene(prepared.frame, prepared.references);
    assert.ok(prepared.aligned.length);
    const result = motion.filter(nearEdge, [edgeLarva], 1, 4, edgeReference, true, prepared);
    assert.equal(result.compared, 1);
    assert.deepEqual(structuredClone(result.boxes), bend ? [{ ...edgeLarva, movimento: true }] : []);
  }
});
