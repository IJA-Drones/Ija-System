import * as ort from './vendor/ort.wasm.min.mjs';

const inputSize = 640;
const plane = inputSize ** 2;
const canvas = new OffscreenCanvas(inputSize, inputSize);
const context = canvas.getContext('2d', { alpha: false, willReadFrequently: true });
const surfaceSize = 96;
const surface = new OffscreenCanvas(surfaceSize, surfaceSize).getContext('2d', { alpha: false, willReadFrequently: true });
surface.imageSmoothingQuality = 'high';
const pixels = new Float32Array(plane * 3);
const areaLabels = ['agua_visivel', 'possivel_acumulo'];
const stages = {
  areas: { labels: areaLabels, minScore: .35 },
  areasAproximacao: { labels: areaLabels, minScore: .29 },
  aguaRasa: { labels: areaLabels, minScore: .29, minScores: { agua_visivel: .22 } },
  larvas: { labels: ['larva'], minScore: .35 },
};
const maxWaterRegions = 2;
const maxLiveTiles = 4;
const liveBudget = 440;
let sweep;
const larvaMotion = createLarvaMotion();
ort.env.wasm.numThreads = self.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1;
ort.env.wasm.wasmPaths = new URL('./vendor/', import.meta.url).href;

function intersection(a, b) {
  const width = Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x));
  const height = Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));
  return width * height;
}

function iou(a, b) {
  const overlap = intersection(a, b);
  return overlap / (a.width * a.height + b.width * b.height - overlap);
}

function suppressDuplicates(candidates, threshold, limit) {
  const kept = [];
  for (const box of candidates.sort((a, b) => b.score - a.score)) {
    if (kept.every(other => box.label !== other.label || iou(box, other) < threshold)) {
      kept.push(box);
      if (kept.length === limit) break;
    }
  }
  return kept;
}

function decodeDetections(output, stage, region, ratio) {
  const stride = 5 + stage.labels.length;
  if (!output || output.dims.length !== 3 || output.dims[0] !== 1 || output.dims[2] !== stride) {
    throw new Error('O formato de saída do modelo está incorreto. Exporte o YOLOX com decodificação ligada.');
  }
  const data = output.data;
  const candidates = [];
  for (let offset = 0; offset < data.length; offset += stride) {
    for (const [index, label] of stage.labels.entries()) {
      const score = data[offset + 4] * data[offset + 5 + index];
      const minScore = stage.minScores?.[label] ?? stage.minScore;
      if (!Number.isFinite(score) || score < minScore || score > 1) continue;
      const [cx, cy, width, height] = data.subarray(offset, offset + 4);
      if (![cx, cy, width, height].every(Number.isFinite)) continue;
      const x0 = Math.max(0, (cx - width / 2) / ratio);
      const y0 = Math.max(0, (cy - height / 2) / ratio);
      const x1 = Math.min(region.width, (cx + width / 2) / ratio);
      const y1 = Math.min(region.height, (cy + height / 2) / ratio);
      if (x1 - x0 < 2 || y1 - y0 < 2) continue;
      candidates.push({ label, score, x: region.x + x0, y: region.y + y0, width: x1 - x0, height: y1 - y0 });
    }
  }
  return stage.labels === areaLabels
    ? suppressDuplicates(candidates, .30, 8)
    : suppressDuplicates(candidates, .45, 24);
}

async function detect(bitmap, region, stage) {
  const ratio = Math.min(inputSize / region.width, inputSize / region.height);
  const width = Math.max(1, Math.floor(region.width * ratio));
  const height = Math.max(1, Math.floor(region.height * ratio));
  context.fillStyle = '#727272';
  context.fillRect(0, 0, inputSize, inputSize);
  context.drawImage(bitmap, region.x, region.y, region.width, region.height, 0, 0, width, height);

  // YOLOX usa BGR, float32 na faixa 0–255, com preenchimento à direita e abaixo.
  const rgba = context.getImageData(0, 0, inputSize, inputSize).data;
  for (let i = 0; i < plane; i++) {
    pixels[i] = rgba[4 * i + 2];
    pixels[plane + i] = rgba[4 * i + 1];
    pixels[2 * plane + i] = rgba[4 * i];
  }

  const input = new ort.Tensor('float32', pixels, [1, 3, inputSize, inputSize]);
  let output;
  try {
    output = await stage.session.run({ images: input });
    return decodeDetections(output.output, stage, region, ratio);
  } finally {
    if (output) for (const tensor of Object.values(output)) tensor.dispose();
    input.dispose();
  }
}

function padRegion(box, bitmap) {
  const x = Math.max(0, Math.floor(box.x - box.width * .12));
  const y = Math.max(0, Math.floor(box.y - box.height * .12));
  const right = Math.min(bitmap.width, Math.ceil(box.x + box.width * 1.12));
  const bottom = Math.min(bitmap.height, Math.ceil(box.y + box.height * 1.12));
  return { x, y, width: right - x, height: bottom - y };
}

function hasVisibleSurface(bitmap, box) {
  surface.drawImage(bitmap, box.x, box.y, box.width, box.height, 0, 0, surfaceSize, surfaceSize);
  const pixels = surface.getImageData(0, 0, surfaceSize, surfaceSize).data;
  const row = surfaceSize * 4;
  let smooth = 0;
  let centralSmooth = 0;
  for (let y = 2; y < surfaceSize; y++) {
    for (let x = 2; x < surfaceSize; x++) {
      const i = y * row + x * 4;
      let dx = 0;
      let dy = 0;
      for (let channel = 0; channel < 3; channel++) {
        const p = i + channel;
        dx = Math.max(dx, Math.abs(pixels[p] - pixels[p - 8]));
        dy = Math.max(dy, Math.abs(pixels[p] - pixels[p - 2 * row]));
      }
      if (dx + dy < 32) {
        smooth++;
        if (x >= 26 && x < 72 && y >= 26 && y < 72) centralSmooth++;
      }
    }
  }
  // Atenua a confusão entre copa de árvores e água em tomadas abertas.
  return smooth >= .55 * (surfaceSize - 2) ** 2 && centralSmooth >= .50 * 46 ** 2;
}

function passesWaterFilter(bitmap, box, threshold) {
  return (box.score >= threshold || box.width * box.height <= bitmap.width * bitmap.height * .04) &&
    hasVisibleSurface(bitmap, box);
}

async function waterCandidates(bitmap, region, stage) {
  if (!stage.session) return [];
  try {
    return (await detect(bitmap, region, stage)).filter(box => box.label === 'agua_visivel');
  } catch (error) {
    console.warn('Não foi possível analisar a água nesta escala.', error);
    return [];
  }
}

async function findAreas(bitmap, full, detail) {
  const detected = await detect(bitmap, full, stages.areas);
  const areas = detected.filter(box => box.label !== 'agua_visivel' ||
    passesWaterFilter(bitmap, box, stages.areas.minScore));
  const primaryWater = areas.filter(box => box.label === 'agua_visivel');
  const closeup = await waterCandidates(bitmap, full, stages.areasAproximacao);
  const primaryProposals = detected.filter(box => box.label === 'agua_visivel');
  const supplemental = closeup.filter(box =>
    (box.score >= .62 || (box.score >= .38 && primaryProposals.some(other => iou(box, other) >= .32))) &&
    hasVisibleSurface(bitmap, box));
  if (!primaryWater.length) {
    const shallow = await waterCandidates(bitmap, full, stages.aguaRasa);
    supplemental.push(...shallow.filter(box =>
      Math.max(box.width, box.height) >= 2 * Math.min(box.width, box.height) &&
      passesWaterFilter(bitmap, box, stages.aguaRasa.minScore)));
  }
  if (!primaryWater.length && !supplemental.length && (detail || primaryProposals.length || closeup.length)) {
    // Uma segunda escala recupera superfícies pequenas e bordas que se perdem no quadro reduzido.
    const stage = stages.areasAproximacao.session ? stages.areasAproximacao : stages.areas;
    const inset = { x: Math.floor(full.width * .16), y: Math.floor(full.height * .16) };
    if (inset.x && inset.y) {
      const zoom = { ...inset, width: full.width - 2 * inset.x, height: full.height - 2 * inset.y };
      const zoomed = await waterCandidates(bitmap, zoom, stage);
      supplemental.push(...zoomed.filter(box => {
        const size = box.width * box.height;
        const supported = primaryProposals.some(other => iou(box, other) >= .32) ||
          (size >= full.width * full.height * .04 && closeup.some(other =>
            iou(box, other) >= .32 || intersection(box, other) >= .90 * size));
        return (box.score >= .62 || (box.score >= .33 && supported)) && hasVisibleSurface(bitmap, box);
      }));
    }
  }
  const water = [...primaryWater];
  for (const box of supplemental.sort((a, b) => b.score - a.score)) {
    if (water.length === 8) break;
    if (water.some(other => iou(box, other) >= .30 ||
      intersection(box, other) >= .75 * Math.min(box.width * box.height, other.width * other.height))) continue;
    areas.push(box);
    water.push(box);
  }
  return { areas, closeup };
}

function tileOffsets(length, side) {
  const intervals = Math.ceil(Math.max(0, length - side) / (side * .82));
  if (!intervals) return [0];
  return Array.from({ length: intervals + 1 }, (_, index) => Math.round(index * (length - side) / intervals));
}

function gridTiles(region) {
  const side = Math.max(768, Math.ceil(Math.max(region.width, region.height) / 4));
  const width = Math.min(side, region.width);
  const height = Math.min(side, region.height);
  const xs = tileOffsets(region.width, width);
  const ys = tileOffsets(region.height, height);
  return ys.flatMap(y => xs.map(x => ({
    x: region.x + x, y: region.y + y, width, height,
  })));
}

function centerTile(region, frame) {
  const width = Math.min(region.width, inputSize);
  const height = Math.min(region.height, inputSize);
  return {
    x: Math.round(Math.max(region.x, Math.min((frame.width - width) / 2, region.x + region.width - width))),
    y: Math.round(Math.max(region.y, Math.min((frame.height - height) / 2, region.y + region.height - height))),
    width, height,
  };
}

function getSweep(full, generation) {
  if (!sweep || sweep.generation !== generation || sweep.width !== full.width || sweep.height !== full.height) {
    const distance = tile => (tile.x + (tile.width - full.width) / 2) ** 2 +
      (tile.y + (tile.height - full.height) / 2) ** 2;
    const grid = gridTiles(full).sort((a, b) => distance(a) - distance(b));
    sweep = {
      generation, width: full.width, height: full.height, grid,
      cursor: 0, visited: 0, focus: 0, preferFocus: false, framesWithoutGlobal: 0, target: null,
    };
  }
  return sweep;
}

function containsCenter(region, box) {
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  return cx >= region.x && cx <= region.x + region.width && cy >= region.y && cy <= region.y + region.height;
}

const maxSide = 1440;
const maxFrameGap = 1.1;
const searchRadius = 36;

function luminance(bitmap, context, width, height) {
  context.drawImage(bitmap, 0, 0, bitmap.width, bitmap.height, 0, 0, width, height);
  const rgba = context.getImageData(0, 0, width, height).data;
  const gray = new Uint8Array(width * height);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
    gray[i] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
  }
  return gray;
}

function background(frame, rect, margin) {
  const { width, height, gray } = frame;
  const cx = (rect.left + rect.right) / 2;
  const cy = (rect.top + rect.bottom) / 2;
  const halfWidth = (rect.right - rect.left) / 2 + 3;
  const halfHeight = (rect.bottom - rect.top) / 2 + 3;
  const rx = Math.max(18, halfWidth + margin);
  const ry = Math.max(18, halfHeight + margin);
  const points = [];
  let sum = 0;
  let squares = 0;
  for (let gy = -4; gy <= 4; gy++) {
    for (let gx = -4; gx <= 4; gx++) {
      const x = Math.round(cx + gx * rx / 4);
      const y = Math.round(cy + gy * ry / 4);
      if (Math.abs(x - cx) <= halfWidth && Math.abs(y - cy) <= halfHeight) continue;
      if (x < searchRadius || y < searchRadius || x >= width - searchRadius || y >= height - searchRadius) continue;
      const index = y * width + x;
      const value = gray[index];
      points.push({ index, value });
      sum += value;
      squares += value * value;
    }
  }
  if (points.length < 22) return null;
  const mean = sum / points.length;
  const contrast = Math.sqrt(Math.max(0, squares / points.length - mean * mean));
  return contrast >= 5.5 ? { points, mean, contrast } : null;
}

function findShift(previous, points, contrast, width) {
  const count = points.length;
  let best = { dx: 0, dy: 0, error: Infinity, brightness: 0 };
  const compared = [];
  function check(dx, dy) {
    let diff = 0;
    let squares = 0;
    const offset = dy * width + dx;
    for (const { index, value } of points) {
      const delta = previous[index + offset] - value;
      diff += delta;
      squares += delta * delta;
    }
    const brightness = diff / count;
    const error = Math.sqrt(Math.max(0, squares / count - brightness * brightness));
    if (error + Math.hypot(dx, dy) * .01 < best.error + Math.hypot(best.dx, best.dy) * .01) {
      best = { dx, dy, error, brightness };
    }
    compared.push({ dx, dy, error });
  }

  // Movimentos curtos são comuns entre dois quadros. Procura também deslocamentos
  // de um pixel, pois a malha mais espaçada pode saltar sobre textura fina.
  for (let dy = -10; dy <= 10; dy++) {
    for (let dx = -10; dx <= 10; dx++) check(dx, dy);
  }
  for (let dy = -searchRadius; dy <= searchRadius; dy += 6) {
    for (let dx = -searchRadius; dx <= searchRadius; dx += 6) check(dx, dy);
  }
  const coarse = best;
  for (let dy = coarse.dy - 5; dy <= coarse.dy + 5; dy++) {
    if (Math.abs(dy) > searchRadius) continue;
    for (let dx = coarse.dx - 5; dx <= coarse.dx + 5; dx++) {
      if (Math.abs(dx) <= searchRadius) check(dx, dy);
    }
  }
  if (best.error > Math.max(7, contrast * .54) || Math.abs(best.brightness) > 30) return null;
  const ambiguous = compared.some(other => Math.hypot(other.dx - best.dx, other.dy - best.dy) >= 9 &&
    other.error < best.error + 1.25);
  return ambiguous ? null : best;
}

function hasLocalChange(frame, previous, rect, patch, shift) {
  const { width, gray } = frame;
  const offset = shift.dy * width + shift.dx;
  const floor = Math.max(10, shift.error * 2.25 + 4);
  const patchWidth = rect.right - rect.left;
  const patchHeight = rect.bottom - rect.top;
  const step = Math.max(1, Math.floor(Math.max(patchWidth, patchHeight) / 22));
  const tolerateEdge = Math.min(patchWidth, patchHeight) >= 9;
  let examined = 0;
  let darkened = 0;
  let lightened = 0;
  for (let y = rect.top; y < rect.bottom; y += step) {
    for (let x = rect.left; x < rect.right; x += step) {
      const index = y * width + x;
      const before = previous[index + offset] - shift.brightness;
      const after = gray[index];
      // Tolera um pixel de erro de alinhamento nas bordas, onde o movimento do
      // drone pode produzir uma faixa clara e outra escura sem mexer no objeto.
      if (after < patch.mean - 7 && before - after >= floor) {
        const p = index + offset;
        const lowest = Math.min(previous[p - 1], previous[p + 1], previous[p - width], previous[p + width]);
        if (!tolerateEdge || lowest - shift.brightness - after >= floor) darkened++;
      }
      if (before < patch.mean - 7 && after - before >= floor) {
        const lowest = Math.min(gray[index - 1], gray[index + 1], gray[index - width], gray[index + width]);
        if (!tolerateEdge || lowest - before >= floor) lightened++;
      }
      examined++;
    }
  }
  // Uma mudança uniforme de brilho não é evidência. Procura um corpo escuro que
  // ganhou contraste e ao menos parte da região que ficou livre na mesma caixa.
  return darkened >= Math.max(2, Math.ceil(examined * .045)) &&
    lightened >= Math.max(1, Math.ceil(examined * .025));
}

function createLarvaMotion() {
  let canvas;
  let context;
  let history = [];

  return {
    reset() { history = []; },

    filter(bitmap, boxes, time, generation, reference) {
      const divisor = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
      const width = Math.max(1, Math.round(bitmap.width * divisor));
      const height = Math.max(1, Math.round(bitmap.height * divisor));
      if (!canvas || canvas.width !== width || canvas.height !== height) {
        canvas = new OffscreenCanvas(width, height);
        context = canvas.getContext('2d', { alpha: false, willReadFrequently: true });
        history = [];
      }
      const last = history.at(-1);
      if (last && (last.generation !== generation || time <= last.time || time - last.time > maxFrameGap)) history = [];
      history = history.filter(old => time - old.time <= maxFrameGap);
      const frame = { width, height, gray: luminance(bitmap, context, width, height), time, generation };
      const references = history.length > 1 ? [history.at(-1), history[0]] : [...history];
      if (reference?.bitmap && reference.geracao === generation && time - reference.tempoVideo >= .065 &&
          time - reference.tempoVideo <= .35 &&
          Math.abs(reference.bitmap.width * height / reference.bitmap.height - width) <= 2 &&
          references.every(old => Math.abs(old.time - reference.tempoVideo) >= .02)) {
        references.unshift({ gray: luminance(reference.bitmap, context, width, height), time: reference.tempoVideo });
      }
      const confirmed = [];
      let compared = 0;
      for (const box of boxes) {
        const rect = {
          left: Math.floor(box.x * width / bitmap.width),
          right: Math.ceil((box.x + box.width) * width / bitmap.width),
          top: Math.floor(box.y * height / bitmap.height),
          bottom: Math.ceil((box.y + box.height) * height / bitmap.height),
        };
        if (rect.left <= searchRadius || rect.top <= searchRadius || rect.right >= width - searchRadius ||
            rect.bottom >= height - searchRadius || rect.right - rect.left < 3 || rect.bottom - rect.top < 3) continue;
        const patch = background(frame, rect, 12);
        if (!patch) continue;
        let reliable = false;
        for (const old of references) {
          const shift = findShift(old.gray, patch.points, patch.contrast, width);
          if (!shift) continue;
          if (Math.max(Math.abs(shift.dx), Math.abs(shift.dy)) > 22) {
            // Um fundo pouco texturizado pode parecer alinhado com um deslocamento incorreto.
            const wider = background(frame, rect, 24);
            const verified = wider && findShift(old.gray, wider.points, wider.contrast, width);
            if (!verified || Math.hypot(shift.dx - verified.dx, shift.dy - verified.dy) > 3) continue;
          }
          reliable = true;
          if (hasLocalChange(frame, old.gray, rect, patch, shift)) {
            confirmed.push({ ...box, movimento: true });
            break;
          }
        }
        if (reliable) compared++;
      }
      history = [...history.slice(-2), frame];
      return { boxes: confirmed, candidates: boxes.length, compared, hasReference: references.length > 0 };
    },
  };
}

async function loadStage(stage, file, version) {
  const modelUrl = new URL('./models/versoes/' + version + '/' + file + '.onnx', import.meta.url);
  const session = await ort.InferenceSession.create(modelUrl.href, {
    executionProviders: ['wasm'],
  });
  if (session.inputNames.length !== 1 || session.inputNames[0] !== 'images' ||
      session.outputNames.length !== 1 || session.outputNames[0] !== 'output') {
    throw new Error('O arquivo ' + file + '.onnx precisa usar a entrada images e a saída output.');
  }
  stage.session = session;
}

self.onmessage = async ({ data }) => {
  if (data.type === 'load') {
    try {
      if (data.versao) {
        stages.areas.minScore = .29;
        stages.larvas.minScore = data.limiarLarvas ?? .50;
      }
      if (data.versaoAproximacao) stages.areas.minScores = { agua_visivel: .22 };
      await loadStage(stages.areas, 'areas', data.versao);
      if (data.versaoAguaRasa) {
        try {
          await loadStage(stages.aguaRasa, 'areas', data.versaoAguaRasa);
        } catch (error) {
          console.warn('Não foi possível carregar a etapa de água rasa.', error);
        }
      }
      if (data.versaoAproximacao) {
        try {
          await loadStage(stages.areasAproximacao, 'areas', data.versaoAproximacao);
        } catch (error) {
          console.warn('Não foi possível carregar a busca em aproximação.', error);
        }
      }
      if (data.larvas) {
        try {
          await loadStage(stages.larvas, 'larvas', data.versao);
        } catch (error) {
          console.warn('Não foi possível carregar o detector de larvas.', error);
        }
      }
      self.postMessage({ type: 'ready', larvas: Boolean(stages.larvas.session) });
    } catch (error) {
      self.postMessage({ type: 'error', message: 'Falha ao carregar os modelos ONNX.' });
      console.error(error);
    }
    return;
  }

  const { bitmap, id } = data;
  try {
    const started = performance.now();
    const full = { x: 0, y: 0, width: bitmap.width, height: bitmap.height };
    const { areas, closeup } = await findAreas(bitmap, full, data.detalhe);
    const searchLarvae = data.buscarLarvas && Boolean(stages.larvas.session);
    const dimensions = { width: bitmap.width, height: bitmap.height };
    if (searchLarvae && !data.detalhe) {
      self.postMessage({ type: 'areas', id, boxes: areas, ...dimensions });
    }
    const scan = searchLarvae ? getSweep(full, data.geracao) : null;
    if (!searchLarvae || data.detalhe) sweep = undefined;
    let tiles = 0;
    let coverage = scan?.visited ?? 0;
    const report = (type, visibleLarvae = [], motion) => self.postMessage({
      type, id, boxes: [...areas, ...visibleLarvae],
      tiles, coverage, totalTiles: scan?.grid.length ?? 0, ...dimensions,
      ...(motion ? { movimento: motion } : {}),
    });
    if (!scan) {
      larvaMotion.reset();
      report('result');
      return;
    }
    const water = areas.filter(box => box.label === 'agua_visivel');
    const focus = water.slice(0, maxWaterRegions);
    for (const box of closeup) {
      if (focus.length === maxWaterRegions) break;
      if (focus.every(other => iou(box, other) < .30)) focus.push(box);
    }
    const target = data.detalhe ? null : scan.target;
    const hints = focus.map(area => centerTile(padRegion(area, bitmap), full))
      .filter(tile => scan.grid.every(other => iou(tile, other) < .90) && (!target || iou(tile, target) < .90));
    const focusedTiles = [...(target ? [target] : []), ...hints.slice(scan.focus), ...hints.slice(0, scan.focus)];
    const larvae = [];
    const inspected = [];
    let globalTiles = 0;
    let focused = 0;
    const limit = data.detalhe ? scan.grid.length + focusedTiles.length : maxLiveTiles;
    while (tiles < limit && (globalTiles < scan.grid.length || focused < focusedTiles.length)) {
      // Alterna a primeira inferência para preservar a aproximação mesmo em aparelhos lentos.
      if (tiles && !data.detalhe && performance.now() - started >= liveBudget) break;
      const focusFirst = !tiles && !data.detalhe && scan.framesWithoutGlobal < 2 &&
        (target || scan.preferFocus);
      const useFocus = focused < focusedTiles.length &&
        (focusFirst || globalTiles > focused || globalTiles === scan.grid.length);
      const tile = useFocus ? focusedTiles[focused] :
        scan.grid[(scan.cursor + globalTiles) % scan.grid.length];
      const boxes = await detect(bitmap, tile, stages.larvas);
      larvae.push(...boxes);
      inspected.push(tile);
      tiles++;
      if (useFocus) focused++;
      else globalTiles++;
    }
    if (!data.detalhe) {
      scan.cursor = (scan.cursor + globalTiles) % scan.grid.length;
      scan.visited = Math.min(scan.grid.length, scan.visited + globalTiles);
      if (hints.length) scan.focus = (scan.focus + Math.max(0, focused - Number(Boolean(target)))) % hints.length;
      scan.preferFocus = !scan.preferFocus;
      scan.framesWithoutGlobal = globalTiles ? 0 : scan.framesWithoutGlobal + 1;
    }
    coverage = data.detalhe ? globalTiles : scan.visited;
    const checkMotion = !data.detalhe && Number.isFinite(data.tempoVideo);
    const visibleLarvae = suppressDuplicates(larvae.filter(box =>
      water.some(area => containsCenter(area, box)) ||
      ((checkMotion || box.score >= .44) && hasVisibleSurface(bitmap, padRegion({
        x: box.x - box.width, y: box.y - box.height, width: box.width * 3, height: box.height * 3,
      }, bitmap)))), .4, 24);
    if (checkMotion) {
      try {
        const { boxes, ...motion } = larvaMotion.filter(bitmap, visibleLarvae, data.tempoVideo, data.geracao, data.referencia);
        scan.target = boxes.length ? inspected.find(tile => containsCenter(tile, boxes[0])) : null;
        report('result', boxes, motion);
      } catch {
        larvaMotion.reset();
        report('result', [], { unavailable: true });
      }
    } else {
      larvaMotion.reset();
      report('result', visibleLarvae);
    }
  } catch (error) {
    self.postMessage({ type: 'error', message: 'Falha ao analisar o quadro. Confira a exportação dos modelos em 640 × 640.' });
    console.error(error);
  } finally {
    bitmap.close();
    data.referencia?.bitmap?.close();
  }
};
