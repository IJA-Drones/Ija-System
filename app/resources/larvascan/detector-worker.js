import * as ort from './vendor/ort.wasm.min.mjs';

const inputSize = 640;
const plane = inputSize ** 2;
const canvas = new OffscreenCanvas(inputSize, inputSize);
const context = canvas.getContext('2d', { alpha: false, willReadFrequently: true });
const surfaceSize = 96;
const surface = new OffscreenCanvas(surfaceSize, surfaceSize).getContext('2d', { alpha: false, willReadFrequently: true });
surface.imageSmoothingQuality = 'high';
const pixels = new Float32Array(plane * 3);
const detailLuma = new Uint8Array(plane);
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
const recordedBudget = 240;
const recordedWaterLifetime = .65;
const crowdedLarvaCount = 3;
let sweep;
let reviewFrame;
let activeReview;
let secondLook;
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

function decodeDetections(output, stage, region, ratio, proposalScore) {
  const stride = 5 + stage.labels.length;
  if (!output || output.dims.length !== 3 || output.dims[0] !== 1 || output.dims[2] !== stride) {
    throw new Error('O formato de saída do modelo está incorreto. Exporte o YOLOX com decodificação ligada.');
  }
  const data = output.data;
  const candidates = [];
  for (let offset = 0; offset < data.length; offset += stride) {
    for (const [index, label] of stage.labels.entries()) {
      const score = data[offset + 4] * data[offset + 5 + index];
      const minScore = proposalScore ?? stage.minScores?.[label] ?? stage.minScore;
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

async function detect(bitmap, region, stage, proposalScore, enhancement = false) {
  const ratio = Math.min(inputSize / region.width, inputSize / region.height);
  const width = Math.max(1, Math.floor(region.width * ratio));
  const height = Math.max(1, Math.floor(region.height * ratio));
  context.fillStyle = '#727272';
  context.fillRect(0, 0, inputSize, inputSize);
  context.drawImage(bitmap, region.x, region.y, region.width, region.height, 0, 0, width, height);

  const detail = enhancement ? { width, height, contrast: enhancement === 'contrast' } : null;
  return detectInput(stage, region, ratio, proposalScore, detail);
}

function sharpenCrop(width, height, radius) {
  // Realça detalhes de luminância. O limite protege contra halos em reflexos e ruído de compressão.
  for (let y = 0; y < height; y++) {
    let i = y * inputSize;
    for (let x = 0; x < width; x++, i++) {
      detailLuma[i] = Math.round(.114 * pixels[i] + .587 * pixels[plane + i] + .299 * pixels[2 * plane + i]);
    }
  }
  for (let y = radius; y < height - radius; y++) {
    let i = y * inputSize + radius;
    for (let x = radius; x < width - radius; x++, i++) {
      const level = detailLuma[i];
      const average = (4 * level + detailLuma[i - radius] + detailLuma[i + radius] +
        detailLuma[i - radius * inputSize] + detailLuma[i + radius * inputSize]) / 8;
      const detail = level - average;
      const correction = Math.sign(detail) * Math.min(12, Math.max(0, Math.abs(detail) - 2) * .85);
      for (let channel = 0; channel < 3; channel++) {
        const offset = i + channel * plane;
        pixels[offset] = Math.max(0, Math.min(255, pixels[offset] + correction));
      }
    }
  }
}

function improveCropContrast(width, height) {
  const gain = 1.6;
  let total = 0;
  for (let y = 0; y < height; y += 3) {
    for (let x = 0; x < width; x += 3) {
      const i = y * inputSize + x;
      total += .114 * pixels[i] + .587 * pixels[plane + i] + .299 * pixels[2 * plane + i];
    }
  }
  const mean = total / (Math.ceil(width / 3) * Math.ceil(height / 3));
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = y * inputSize + x;
      const deviation = .114 * pixels[i] + .587 * pixels[plane + i] + .299 * pixels[2 * plane + i] - mean;
      const offset = Math.max(-24, Math.min(24, (gain - 1) * deviation));
      for (let channel = 0; channel < 3; channel++) {
        const index = i + channel * plane;
        pixels[index] = Math.max(0, Math.min(255, pixels[index] + offset));
      }
    }
  }
}

async function detectInput(stage, region, ratio, proposalScore, detailBounds) {
  // YOLOX usa BGR, float32 na faixa 0–255, com preenchimento à direita e abaixo.
  const rgba = context.getImageData(0, 0, inputSize, inputSize).data;
  for (let i = 0; i < plane; i++) {
    pixels[i] = rgba[4 * i + 2];
    pixels[plane + i] = rgba[4 * i + 1];
    pixels[2 * plane + i] = rgba[4 * i];
  }

  if (detailBounds?.contrast) improveCropContrast(detailBounds.width, detailBounds.height);
  else if (detailBounds) sharpenCrop(detailBounds.width, detailBounds.height, Math.max(1, Math.min(3, Math.round(ratio))));

  const input = new ort.Tensor('float32', pixels, [1, 3, inputSize, inputSize]);
  let output;
  try {
    output = await stage.session.run({ images: input });
    return decodeDetections(output.output, stage, region, ratio, proposalScore);
  } finally {
    if (output) for (const tensor of Object.values(output)) tensor.dispose();
    input.dispose();
  }
}

async function detectPanel(bitmap, tiles, score) {
  const side = inputSize / 2;
  const inset = 5;
  const span = side - 2 * inset;
  context.fillStyle = '#727272';
  context.fillRect(0, 0, inputSize, inputSize);
  const slots = tiles.map((tile, index) => {
    const x = index % 2 * side + inset, y = Math.floor(index / 2) * side + inset;
    context.drawImage(bitmap, tile.x, tile.y, tile.width, tile.height, x, y, span, span);
    return { x, y, tile };
  });
  const boxes = await detectInput(stages.larvas, { x: 0, y: 0, width: inputSize, height: inputSize }, 1, score);
  return boxes.flatMap(box => {
    const slot = slots.find(({ x, y }) => box.x >= x + 1 && box.y >= y + 1 &&
      box.x + box.width <= x + span - 1 && box.y + box.height <= y + span - 1);
    if (!slot) return [];
    const ratio = slot.tile.width / span;
    return [{ ...box, x: slot.tile.x + (box.x - slot.x) * ratio, y: slot.tile.y + (box.y - slot.y) * ratio,
      width: box.width * ratio, height: box.height * ratio }];
  });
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

function hasBrightColoredFragment(bitmap, box, frame) {
  const extent = Math.max(box.width, box.height);
  if (extent > 110 || Math.min(box.width, box.height) < 12) return false;
  const margin = Math.max(8, Math.min(25, Math.floor(extent / 2)));
  const x = Math.max(0, box.x - margin), y = Math.max(0, box.y - margin);
  const w = Math.min(bitmap.width, box.x + box.width + margin) - x;
  const h = Math.min(bitmap.height, box.y + box.height + margin) - y;
  if (w <= box.width || h <= box.height) return false;

  surface.drawImage(bitmap, x, y, w, h, 0, 0, surfaceSize, surfaceSize);
  const rgba = surface.getImageData(0, 0, surfaceSize, surfaceSize).data;
  const left = Math.ceil((box.x - x) * surfaceSize / w);
  const top = Math.ceil((box.y - y) * surfaceSize / h);
  const right = Math.floor((box.x + box.width - x) * surfaceSize / w);
  const bottom = Math.floor((box.y + box.height - y) * surfaceSize / h);

  const surround = [[], [], []];
  for (let row = 1; row < surfaceSize; row += 3) {
    for (let col = 1; col < surfaceSize; col += 3) {
      if (row >= top && row < bottom && col >= left && col < right) continue;
      const i = (row * surfaceSize + col) * 4;
      surround[0].push(rgba[i]);
      surround[1].push(rgba[i + 1]);
      surround[2].push(rgba[i + 2]);
    }
  }
  const [r0, g0, b0] = surround.map(values => values.sort((a, b) => a - b)[Math.floor(values.length / 2)]);
  let tinted = 0, bright = 0, pale = 0;
  let coloredGlint = 0, brightGlint = 0, darkBody = 0;
  const surroundingLight = .299 * r0 + .587 * g0 + .114 * b0;
  for (let row = top; row < bottom; row++) {
    for (let col = left; col < right; col++) {
      const i = (row * surfaceSize + col) * 4;
      const red = rgba[i] - r0, green = rgba[i + 1] - g0, blue = rgba[i + 2] - b0;
      const light = .299 * red + .587 * green + .114 * blue;
      const spread = Math.max(rgba[i], rgba[i + 1], rgba[i + 2]) - Math.min(rgba[i], rgba[i + 1], rgba[i + 2]);
      if (light >= 28 && light + surroundingLight >= 155 && spread <= 45) pale++;
      if (light <= -9) darkBody++;
      if (light >= 16 && spread >= 30 && red - blue >= 14 && green - blue >= 12) {
        coloredGlint++;
        if (light >= 34) brightGlint++;
      }
      if (light < 10 || red - blue < 22 || green - blue < 14) continue;
      tinted++;
      if (light >= 23) bright++;
    }
  }
  const samples = (right - left) * (bottom - top);
  if (samples <= 0) return false;
  // Uma partícula colorida pode ocupar só uma parte da caixa e deixar uma sombra pequena ao lado.
  if (coloredGlint >= .059 * samples && brightGlint >= .018 * samples && darkBody <= 3.2 * coloredGlint) return true;
  if (bright < .075 * samples) return false;
  // Uma borda contínua pode ocupar boa parte da caixa e diluir a cor do fragmento preso a ela.
  return tinted >= .138 * samples || Boolean(frame && pale >= .085 * samples &&
    crossesStrongSurfaceBoundary(frame, reviewBounds(bitmap, frame, box)));
}

function hasDenseDebris(bitmap, box) {
  if (box.score < .42 || Math.min(box.width, box.height) < 48) return false;
  const inset = .15;
  surface.drawImage(bitmap, box.x + box.width * inset, box.y + box.height * inset,
    box.width * (1 - 2 * inset), box.height * (1 - 2 * inset), 0, 0, surfaceSize, surfaceSize);
  const rgba = surface.getImageData(0, 0, surfaceSize, surfaceSize).data;
  const gray = new Uint8Array(surfaceSize ** 2);
  for (let i = 0; i < gray.length; i++) {
    gray[i] = (rgba[i * 4] + 2 * rgba[i * 4 + 1] + rgba[i * 4 + 2]) / 4;
  }
  // Exige partículas escuras em várias partes internas da área de água.
  let patches = 0;
  for (let top = 6; top < 86; top += 28) {
    for (let left = 6; left < 86; left += 28) {
      let particles = 0;
      for (let y = top; y < top + 24; y++) {
        for (let x = left; x < left + 24; x++) {
          const i = y * surfaceSize + x;
          const level = gray[i] + 14;
          const horizontal = (gray[i - 4] + gray[i + 4]) / 2;
          const vertical = (gray[i - 4 * surfaceSize] + gray[i + 4 * surfaceSize]) / 2;
          if (level <= Math.min(horizontal, vertical)) particles++;
        }
      }
      if (particles >= 58) patches++;
    }
  }
  return patches >= 5;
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

function gridTiles(region, minSide = 768, divisions = 4) {
  const side = Math.max(minSide, Math.ceil(Math.max(region.width, region.height) / divisions));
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
      cursor: 0, visited: 0, focus: 0, preferFocus: false, framesWithoutGlobal: 0, target: null, revisit: null,
    };
  }
  return sweep;
}

function containsCenter(region, box) {
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  return cx >= region.x && cx <= region.x + region.width && cy >= region.y && cy <= region.y + region.height;
}

function hasLarvaSurface(bitmap, box, water, checkMotion) {
  return water.some(area => containsCenter(area, box)) ||
    ((checkMotion || box.score >= .44) && hasVisibleSurface(bitmap, padRegion({
      x: box.x - box.width, y: box.y - box.height, width: box.width * 3, height: box.height * 3,
    }, bitmap)));
}

const maxSide = 1440;
const maxFrameGap = 1.1;
const searchRadius = 36;
const sceneSearchRadius = 64;

function luminance(bitmap, context, width, height) {
  context.drawImage(bitmap, 0, 0, bitmap.width, bitmap.height, 0, 0, width, height);
  const rgba = context.getImageData(0, 0, width, height).data;
  const gray = new Uint8Array(width * height);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
    gray[i] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
  }
  return gray;
}

function background(frame, rect, margin, bounds = {
  left: searchRadius, top: searchRadius, right: frame.width - searchRadius, bottom: frame.height - searchRadius,
}, minContrast = 5.5) {
  const { width, gray } = frame;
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
      if (x < bounds.left || y < bounds.top || x >= bounds.right || y >= bounds.bottom) continue;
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
  return contrast >= minContrast ? { points, mean, contrast } : null;
}

function measureShift(previous, points, offset) {
  let sum = 0;
  let squares = 0;
  for (const { index, value } of points) {
    const delta = previous[index + offset] - value;
    sum += delta;
    squares += delta * delta;
  }
  const brightness = sum / points.length;
  const error = Math.sqrt(Math.max(0, squares / points.length - brightness * brightness));
  return { brightness, error };
}

function overlap(width, height, { dx, dy }, padding) {
  return {
    left: Math.max(padding, padding - dx), right: Math.min(width - padding, width - padding - dx),
    top: Math.max(padding, padding - dy), bottom: Math.min(height - padding, height - padding - dy),
  };
}

function compareWithScene(frame, old, rect, scene) {
  const { width, height } = frame;
  const radius = 2;
  const bounds = overlap(width, height, scene, radius + 1);
  if (old.valid) {
    bounds.left = Math.max(bounds.left, old.valid.left + radius + 1 - scene.dx);
    bounds.top = Math.max(bounds.top, old.valid.top + radius + 1 - scene.dy);
    bounds.right = Math.min(bounds.right, old.valid.right - radius - 1 - scene.dx);
    bounds.bottom = Math.min(bounds.bottom, old.valid.bottom - radius - 1 - scene.dy);
  }
  const patch = background(frame, rect, 12, bounds, 2) ?? background(frame, rect, 24, bounds, 2) ??
    (scene.error < 6 ? background(frame, rect, 36, bounds, .8) : null);
  if (!patch) return null;
  const wider = Math.max(Math.abs(scene.dx), Math.abs(scene.dy)) > 20 ?
    background(frame, rect, 36, bounds, patch.contrast < 2 ? .8 : 2) : null;
  let best;
  for (let dy = scene.dy - radius; dy <= scene.dy + radius; dy++) {
    for (let dx = scene.dx - radius; dx <= scene.dx + radius; dx++) {
      const { left, top, right, bottom } = overlap(width, height, { dx, dy }, 1);
      if (rect.left < left || rect.top < top || rect.right > right || rect.bottom > bottom) continue;
      if (old.valid && (rect.left + dx <= old.valid.left || rect.top + dy <= old.valid.top ||
          rect.right + dx >= old.valid.right || rect.bottom + dy >= old.valid.bottom)) continue;
      const offset = dy * width + dx;
      const shift = measureShift(old.gray, patch.points, offset);
      if (Math.abs(shift.brightness) > 30 || shift.error > Math.max(4, patch.contrast * .5)) continue;
      if (Math.max(Math.abs(dx), Math.abs(dy)) > 22 &&
          (!wider || measureShift(old.gray, wider.points, offset).error > Math.max(7, wider.contrast * .54))) continue;
      const cost = shift.error + .12 * Math.hypot(dx - scene.dx, dy - scene.dy);
      if (!best || cost < best.cost) best = { shift: { dx, dy, ...shift }, patch, cost };
    }
  }
  return best;
}

function alignShakenFrame(frame, old, current = reducedScene(frame)) {
  if (old.valid || current.cols < 180 || current.rows < 100) return null;
  const scaled = reducedScene({ ...frame, gray: old.gray });
  const { cols, rows, factor, image } = current;
  // A imagem reduzida permite procurar deslocamentos maiores sem comparar o corpo da larva.
  const radius = 26;
  const points = [];
  let sum = 0, squares = 0;
  for (let y = radius + 2; y < rows - radius - 2; y += 5) {
    for (let x = radius + 2; x < cols - radius - 2; x += 7) {
      const index = y * cols + x, value = image[index];
      const contrast = Math.max(Math.abs(image[index + 2] - image[index - 2]),
        Math.abs(image[index + 2 * cols] - image[index - 2 * cols]));
      if (contrast < 6) continue;
      points.push({ index, value });
      sum += value;
      squares += value * value;
    }
  }
  if (points.length < 30) return null;
  const contrast = Math.sqrt(squares / points.length - (sum / points.length) ** 2);
  let best = null, second = null;
  const tried = [];
  for (let dy = -radius; dy <= radius; dy++) {
    for (let dx = -radius; dx <= radius; dx++) {
      const measured = measureShift(scaled.image, points, dy * cols + dx);
      const cost = measured.error + .018 * Math.hypot(dx, dy);
      const candidate = { ...measured, dx, dy, cost };
      tried.push(candidate);
      if (!best || cost < best.cost) best = candidate;
    }
  }
  if (best.error > Math.max(4.5, Math.min(9.5, contrast * .29)) || Math.abs(best.brightness) > 25 ||
      Math.hypot(best.dx, best.dy) < 6) return null;
  for (const item of tried) {
    if (Math.hypot(item.dx - best.dx, item.dy - best.dy) >= 3 && (!second || item.cost < second.cost)) second = item;
  }
  if (second && second.cost - best.cost < Math.max(.6, best.error * .12)) return null;
  return { dx: best.dx * factor, dy: best.dy * factor, brightness: best.brightness, error: best.error };
}

function findShift(previous, points, contrast, width, radius = searchRadius) {
  let best = { dx: 0, dy: 0, error: Infinity, brightness: 0 };
  const compared = [];
  function check(dx, dy) {
    const { brightness, error } = measureShift(previous, points, dy * width + dx);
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
  const step = radius === searchRadius ? 6 : 8;
  for (let dy = -radius; dy <= radius; dy += step) {
    for (let dx = -radius; dx <= radius; dx += step) check(dx, dy);
  }
  const coarse = best;
  for (let dy = coarse.dy - 5; dy <= coarse.dy + 5; dy++) {
    if (Math.abs(dy) > radius) continue;
    for (let dx = coarse.dx - 5; dx <= coarse.dx + 5; dx++) {
      if (Math.abs(dx) <= radius) check(dx, dy);
    }
  }
  if (best.error > Math.max(7, contrast * .54) || Math.abs(best.brightness) > 30) return null;
  const separation = radius === sceneSearchRadius ? Math.min(1.25, Math.max(.2, best.error * .12)) : 1.25;
  const ambiguous = compared.some(other => Math.hypot(other.dx - best.dx, other.dy - best.dy) >= 9 &&
    other.error < best.error + separation);
  return ambiguous ? null : best;
}

function alignScene(frame, references, recover = false) {
  if (!references.length) return [];
  const { width, height, gray } = frame;
  const margin = sceneSearchRadius + 8;
  const points = [];
  let sum = 0, squares = 0;
  for (let y = margin; y < height - margin; y += Math.max(12, Math.round(height / 22))) {
    for (let x = margin; x < width - margin; x += Math.max(12, Math.round(width / 27))) {
      const index = y * width + x, value = gray[index];
      points.push({ index, value });
      sum += value;
      squares += value * value;
    }
  }
  if (points.length < 22) return [];
  const contrast = Math.sqrt(Math.max(0, squares / points.length - (sum / points.length) ** 2));
  const results = references.map(old => ({ old, shift: findShift(old.gray, points, contrast, width, sceneSearchRadius) }));
  if (recover && results.filter(({ shift }) => shift?.error < 3.4).length < 2) {
    const current = reducedScene(frame);
    for (const entry of results.filter(({ shift }) => !shift || shift.error >= 3.4)
      .sort((a, b) => Math.abs(a.old.time - frame.time) - Math.abs(b.old.time - frame.time)).slice(0, 4)) {
      if (Math.abs(entry.old.time - frame.time) > .37) continue;
      const found = alignShakenFrame(frame, entry.old, current);
      if (found) entry.shift = { ...found, recovered: true };
    }
  }
  return results.filter(({ shift }) => shift && shift.error <= 10);
}

function reducedScene(frame) {
  const { width, height, gray } = frame;
  const factor = Math.max(1, Math.floor(Math.max(width, height) / 360));
  const cols = Math.floor(width / factor), rows = Math.floor(height / factor);
  const image = new Uint8Array(cols * rows);
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      let sum = 0;
      for (let yy = 0; yy < factor; yy++) {
        for (let xx = 0; xx < factor; xx++) sum += gray[(y * factor + yy) * width + x * factor + xx];
      }
      image[y * cols + x] = Math.round(sum / (factor * factor));
    }
  }
  return { cols, rows, image, factor };
}

function sceneSamples(frame, offset) {
  const { cols, rows, image } = frame;
  const points = [];
  for (let y = Math.round(rows * .17) + offset; y < rows * .83; y += 7) {
    for (let x = Math.round(cols * .15) + offset; x < cols * .85; x += 9) {
      points.push({ x: x - (cols - 1) / 2, y: y - (rows - 1) / 2, value: image[y * cols + x] });
    }
  }
  return points;
}

function zoomError(older, points, scale, dx, dy) {
  const { cols, rows, image } = older;
  const cx = (cols - 1) / 2 + dx, cy = (rows - 1) / 2 + dy;
  let count = 0, sum = 0, squares = 0, sumLevel = 0, squareLevel = 0;
  for (const { x, y, value } of points) {
    const ox = Math.round(cx + x * scale), oy = Math.round(cy + y * scale);
    if (ox < 0 || oy < 0 || ox >= cols || oy >= rows) continue;
    const delta = image[oy * cols + ox] - value;
    count++;
    sum += delta;
    squares += delta * delta;
    sumLevel += value;
    squareLevel += value * value;
  }
  if (count < Math.max(60, points.length * .77)) return { error: Infinity, brightness: 0, contrast: 0 };
  const brightness = sum / count;
  const error = Math.sqrt(Math.max(0, squares / count - brightness * brightness));
  const contrast = Math.sqrt(Math.max(0, squareLevel / count - (sumLevel / count) ** 2));
  return { error, brightness, contrast };
}

function findZoom(older, points, validation) {
  let best = { score: Infinity };
  function check(scale, dx, dy) {
    const result = zoomError(older, points, scale, dx, dy);
    const score = result.error + Math.hypot(dx, dy) * .03 + Math.abs(1 - scale) * 4;
    if (score < best.score) best = { ...result, score, scale, dx, dy };
  }
  // Primeiro procura a escala no quadro reduzido, depois refina o deslocamento.
  for (let step = -6; step <= 8; step++) {
    const scale = 1 + step * .04;
    for (let dy = -24; dy <= 24; dy += 6) {
      for (let dx = -18; dx <= 18; dx += 6) check(scale, dx, dy);
    }
  }
  for (const [distance, increment, scales] of [[4, 1, .01], [1, .5, .003]]) {
    if (!Number.isFinite(best.score)) return null;
    const center = best;
    for (let sy = -distance; sy <= distance; sy += increment) {
      for (let sx = -distance; sx <= distance; sx += increment) {
        for (let k = -3; k <= 3; k++) check(center.scale + k * scales, center.dx + sx, center.dy + sy);
      }
    }
  }
  const verified = zoomError(older, validation, best.scale, best.dx, best.dy);
  if (verified.contrast < 7 || verified.error > Math.min(7, Math.max(2.75, verified.contrast * .23)) ||
      Math.abs(verified.brightness) > 25) return null;
  return { ...best, error: verified.error, brightness: verified.brightness };
}

function warpZoom(frame, old, transform, factor) {
  const { width, height } = frame;
  const { scale } = transform;
  const cx = (width - 1) / 2, cy = (height - 1) / 2;
  const tx = (1 - scale) * cx + transform.dx * factor;
  const ty = (1 - scale) * cy + transform.dy * factor;
  const valid = {
    left: Math.max(0, Math.ceil(-tx / scale)), right: Math.min(width, Math.ceil((width - 1 - tx) / scale)),
    top: Math.max(0, Math.ceil(-ty / scale)), bottom: Math.min(height, Math.ceil((height - 1 - ty) / scale)),
  };
  const gray = new Uint8Array(width * height);
  const xs = new Int32Array(width), fractions = new Float32Array(width);
  for (let x = valid.left; x < valid.right; x++) {
    const ox = x * scale + tx;
    xs[x] = Math.floor(ox);
    fractions[x] = ox - xs[x];
  }
  for (let y = valid.top; y < valid.bottom; y++) {
    const oy = y * scale + ty;
    const row = Math.floor(oy) * width;
    const fy = oy - Math.floor(oy);
    for (let x = valid.left; x < valid.right; x++) {
      const p = row + xs[x], fx = fractions[x];
      const a = old.gray[p] + (old.gray[p + 1] - old.gray[p]) * fx;
      const b = old.gray[p + width] + (old.gray[p + width + 1] - old.gray[p + width]) * fx;
      gray[y * width + x] = Math.round(a + (b - a) * fy);
    }
  }
  return { ...old, gray, valid };
}

function compensateZoom(sample) {
  if (sample.aligned.length >= 2 || sample.references.length < 2 ||
      Math.min(sample.frame.width, sample.frame.height) < 160) return;
  const current = reducedScene(sample.frame);
  const points = sceneSamples(current, 0);
  const validation = sceneSamples(current, 3);
  let tried = 0;
  sample.references = sample.references.map(old => {
    if (sample.aligned.some(item => item.old === old) || tried >= 3) return old;
    tried++;
    const reduced = reducedScene({ ...sample.frame, gray: old.gray });
    const transform = findZoom(reduced, points, validation);
    if (!transform) return old;
    // A geometria reamostrada é usada somente para comparar o movimento.
    const aligned = warpZoom(sample.frame, old, transform, current.factor);
    sample.aligned.push({ old: aligned, shift: { dx: 0, dy: 0, error: transform.error, brightness: transform.brightness } });
    return aligned;
  });
}

function smoothRegistration(scene) {
  const { cols, rows, image } = scene;
  const luma = new Uint8Array(image.length);
  for (let y = 1; y < rows - 1; y++) {
    for (let x = 1; x < cols - 1; x++) {
      const i = y * cols + x;
      luma[i] = (image[i] * 4 + image[i - 1] + image[i + 1] + image[i - cols] + image[i + cols]) / 8;
    }
  }
  return luma;
}

function registrationPoints(data, cols, rows, offset) {
  const points = [];
  for (let y = 18 + offset; y < rows - 18; y += 9) {
    for (let x = 19 + offset; x < cols - 19; x += 11) {
      const i = y * cols + x;
      const activity = Math.max(Math.abs(data[i - 2] - data[i + 2]), Math.abs(data[i - 2 * cols] - data[i + 2 * cols]));
      if (activity >= 3) points.push({ x: x - (cols - 1) / 2, y: y - (rows - 1) / 2, value: data[i] });
    }
  }
  return points;
}

function registrationError(older, cols, rows, points, dx, dy, scale, angle) {
  const a = scale * Math.cos(angle), b = scale * Math.sin(angle);
  const tx = (cols - 1) / 2 + dx, ty = (rows - 1) / 2 + dy;
  let sum = 0, squared = 0, freshSum = 0, freshSq = 0, count = 0;
  for (const { x, y, value } of points) {
    const px = a * x - b * y + tx, py = b * x + a * y + ty;
    const ix = Math.floor(px), iy = Math.floor(py);
    if (ix < 2 || iy < 2 || ix >= cols - 3 || iy >= rows - 3) continue;
    const i = iy * cols + ix, fx = px - ix, fy = py - iy;
    const u = older[i] + (older[i + 1] - older[i]) * fx;
    const v = older[i + cols] + (older[i + cols + 1] - older[i + cols]) * fx;
    const delta = u + (v - u) * fy - value;
    sum += delta;
    squared += delta * delta;
    freshSum += value;
    freshSq += value * value;
    count++;
  }
  if (count < Math.max(42, points.length * .66)) return { error: Infinity, brightness: 0, contrast: 0 };
  const brightness = sum / count;
  return { error: Math.sqrt(Math.max(0, squared / count - brightness ** 2)), brightness,
    contrast: Math.sqrt(Math.max(0, freshSq / count - (freshSum / count) ** 2)) };
}

function findReviewSimilarity(frame, old, current = reducedScene(frame), allowLocalVerification = false) {
  if (old.valid || current.cols < 160 || current.rows < 90) return null;
  const { cols, rows } = current;
  const fresh = smoothRegistration(current);
  const earlier = smoothRegistration(reducedScene({ ...frame, gray: old.gray }));
  const points = registrationPoints(fresh, cols, rows, 0);
  const validation = registrationPoints(fresh, cols, rows, 4);
  if (points.length < 52 || validation.length < 42) return null;
  let best = { dx: 0, dy: 0, scale: 1, angle: 0, cost: Infinity };
  function tryTransform(dx, dy, scale, angle, sample = points) {
    const result = registrationError(earlier, cols, rows, sample, dx, dy, scale, angle);
    const cost = result.error + .013 * Math.hypot(dx, dy) + 4 * Math.abs(1 - scale) + 7 * Math.abs(angle);
    if (cost < best.cost) best = { ...result, dx, dy, scale, angle, cost };
  }
  const coarse = points.filter((_, i) => i % 2 === 0);
  const gap = Math.abs(old.time - frame.time);
  const nx = Math.ceil(cols * (gap <= .16 ? .13 : .25) / 9);
  const ny = Math.ceil(rows * (gap <= .16 ? .19 : .34) / 9);
  for (let y = -ny; y <= ny; y++) {
    for (let x = -nx; x <= nx; x++) {
      for (const scale of [.92, 1, 1.08]) {
        for (const theta of [-.045, 0, .045]) tryTransform(x * 9, y * 9, scale, theta, coarse);
      }
    }
  }
  if (allowLocalVerification && gap <= .28) {
    // Entre quadros próximos, uma malha curta evita saltar sobre um deslocamento pequeno.
    for (let dy = -18; dy <= 18; dy += 2) {
      for (let dx = -24; dx <= 24; dx += 2) tryTransform(dx, dy, 1, 0, coarse);
    }
  }
  if (!Number.isFinite(best.cost)) return null;
  // As amostras intercaladas validam uma geometria única, sem se basear na caixa da larva.
  best = { ...best, cost: Infinity };
  const center = best;
  for (let dy = -6; dy <= 6; dy += 3) {
    for (let dx = -6; dx <= 6; dx += 3) {
      for (const scale of [-.045, -.022, 0, .022, .045]) {
        for (const angle of [-.022, 0, .022]) {
          tryTransform(center.dx + dx, center.dy + dy, center.scale + scale, center.angle + angle);
        }
      }
    }
  }
  for (const [motion, zoom, rotation] of [[1.35,.011,.010],[.65,.005,.0045],[.28,.0025,.002]]) {
    for (let pass = 0; pass < 2; pass++) {
      const at = best;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        tryTransform(at.dx + dx * motion, at.dy + dy * motion, at.scale, at.angle);
      }
      const xy = best;
      for (let a = -1; a <= 1; a++) for (let s = -1; s <= 1; s++) {
        tryTransform(xy.dx, xy.dy, xy.scale + s * zoom, xy.angle + a * rotation);
      }
    }
  }
  const check = registrationError(earlier, cols, rows, validation, best.dx, best.dy, best.scale, best.angle);
  if (Math.abs(check.brightness) > 22 || Math.abs(best.angle) > .115 || Math.abs(1 - best.scale) > .15) return null;
  const strict = check.contrast >= 7 && check.error <= Math.min(9, Math.max(3.5, check.contrast * .24));
  const verifyLocally = !strict && allowLocalVerification && check.contrast >= 18 &&
    check.error <= Math.min(10.5, check.contrast * .42) && gap <= .235;
  return strict || verifyLocally ? { ...best, error: check.error, brightness: check.brightness, verifyLocally } : null;
}

function warpReviewSimilarity(frame, old, transform, factor) {
  const { width, height } = frame;
  const a = transform.scale * Math.cos(transform.angle), b = transform.scale * Math.sin(transform.angle);
  const cx = (width - 1) / 2, cy = (height - 1) / 2;
  const tx = (1 - a) * cx + b * cy + transform.dx * factor;
  const ty = (1 - a) * cy - b * cx + transform.dy * factor;
  const valid = {
    left: Math.max(0, Math.ceil((1 - tx - Math.min(0, -b * (height - 1))) / a)),
    right: Math.min(width, Math.floor((width - 2 - tx - Math.max(0, -b * (height - 1))) / a) + 1),
    top: Math.max(0, Math.ceil((1 - ty - Math.min(0, b * (width - 1))) / a)),
    bottom: Math.min(height, Math.floor((height - 2 - ty - Math.max(0, b * (width - 1))) / a) + 1),
  };
  const gray = new Uint8Array(width * height);
  for (let y = valid.top; y < valid.bottom; y++) {
    let px = a * valid.left - b * y + tx, py = b * valid.left + a * y + ty;
    for (let x = valid.left; x < valid.right; x++, px += a, py += b) {
      const ix = Math.floor(px), iy = Math.floor(py), fx = px - ix, fy = py - iy;
      const i = iy * width + ix;
      const u = old.gray[i] + (old.gray[i + 1] - old.gray[i]) * fx;
      const v = old.gray[i + width] + (old.gray[i + width + 1] - old.gray[i + width]) * fx;
      gray[y * width + x] = Math.round(u + (v - u) * fy);
    }
  }
  return { ...old, gray, valid };
}

function stabilizeReviewReferences(sample, available, inspectPartialWater = false) {
  const frame = sample.frame;
  const comparable = sample.reviewAligned ?? sample.aligned;
  const clean = comparable.filter(({ shift }) => shift.error <= 3.5);
  if (clean.length >= 3) return comparable;
  const current = reducedScene(frame);
  const remaining = available.filter(old => !clean.some(entry => Math.abs(entry.old.time - old.time) < .025) &&
    Math.abs(old.time - frame.time) <= .36).sort((a,b) => Math.abs(a.time - frame.time) - Math.abs(b.time - frame.time));
  const warped = [];
  const tried = remaining.slice(0, 4).map(old => ({ old, fit: findReviewSimilarity(frame, old, current) }));
  const alignedTimes = comparable.map(({ old }) => old.time);
  for (const { old, fit } of tried) {
    if (fit && !alignedTimes.some(time => Math.abs(old.time - time) < .025)) alignedTimes.push(old.time);
  }
  const needsLocalVerification = inspectPartialWater || alignedTimes.length < 2;
  for (const { old, fit: initial } of tried) {
    const fit = initial ?? (needsLocalVerification ? findReviewSimilarity(frame, old, current, true) : null);
    if (!fit) continue;
    const stabilized = warpReviewSimilarity(frame, old, fit, current.factor);
    warped.push({ old: stabilized, shift: { dx: 0, dy: 0, error: fit.error, brightness: fit.brightness,
      stabilized: true, verifyLocally: fit.verifyLocally } });
  }
  const timestamps = warped.map(entry => entry.old.time);
  return [...comparable.filter(entry => !timestamps.some(t => Math.abs(t - entry.old.time) < .025)), ...warped];
}

function motionReferences(aligned, width, height) {
  return aligned.map(({ old, shift }) => {
    const bounds = overlap(width, height, shift, 1);
    if (old.valid) {
      bounds.left = Math.max(bounds.left, old.valid.left + 1 - shift.dx);
      bounds.top = Math.max(bounds.top, old.valid.top + 1 - shift.dy);
      bounds.right = Math.min(bounds.right, old.valid.right - 1 - shift.dx);
      bounds.bottom = Math.min(bounds.bottom, old.valid.bottom - 1 - shift.dy);
    }
    return { gray: old.gray, offset: shift.dx + shift.dy * width, brightness: shift.brightness, ...bounds };
  });
}

function motionTile(frame, aligned, bitmap, previousTile) {
  if (!aligned.length) return null;
  const { width, height, gray } = frame;
  const margin = 5;
  const references = motionReferences(aligned, width, height);
  const xScale = width / bitmap.width, yScale = height / bitmap.height;
  const left = previousTile ? Math.max(margin, Math.floor(previousTile.x * xScale)) : margin;
  const top = previousTile ? Math.max(margin, Math.floor(previousTile.y * yScale)) : margin;
  const right = previousTile ? Math.min(width - margin, Math.ceil((previousTile.x + previousTile.width) * xScale)) : width - margin;
  const bottom = previousTile ? Math.min(height - margin, Math.ceil((previousTile.y + previousTile.height) * yScale)) : height - margin;
  let best = null, score = 8;
  for (let y = top; y < bottom; y++) {
    for (let x = left; x < right; x++) {
      const p = y * width + x;
      const contrast = (gray[p - 4] + gray[p + 4] + gray[p - 4 * width] + gray[p + 4 * width]) / 4 - gray[p];
      if (contrast <= score) continue;
      for (const ref of references) {
        if (x < ref.left || x >= ref.right || y < ref.top || y >= ref.bottom) continue;
        const q = p + ref.offset;
        const levels = ref.gray;
        const prior = Math.min(levels[q], levels[q - 1], levels[q + 1], levels[q - width], levels[q + width]);
        const change = Math.min(contrast, prior - ref.brightness - gray[p]);
        if (change <= score) continue;
        score = change;
        best = { x, y };
      }
    }
  }
  return best ? tileAround(frame, bitmap, best, 320) : null;
}

function tileAround(frame, bitmap, point, side) {
  const size = Math.min(side, bitmap.width, bitmap.height);
  return {
    x: Math.round(Math.max(0, Math.min(bitmap.width - size, point.x * bitmap.width / frame.width - size / 2))),
    y: Math.round(Math.max(0, Math.min(bitmap.height - size, point.y * bitmap.height / frame.height - size / 2))),
    width: size, height: size,
  };
}

function rankSubtleWaterMotion(frame, aligned, bitmap, water) {
  const { width, height, gray } = frame;
  const scale = bitmap.width / width;
  const clean = aligned.filter(({ old, shift }) => shift.error <= 6.4 && Math.abs(old.time - frame.time) <= .5);
  if (clean.length < 2 || !water.length) return [];
  const references = motionReferences(clean, width, height);
  const stride = width + 1;
  const integral = new Uint32Array(stride * (height + 1));
  for (let y = 0; y < height; y++) {
    let sum = 0;
    for (let x = 0; x < width; x++) {
      sum += gray[y * width + x];
      integral[(y + 1) * stride + x + 1] = sum + integral[y * stride + x + 1];
    }
  }
  const foreground = new Uint8Array(gray.length);
  const temporal = new Uint8Array(gray.length);
  const marks = [];
  for (const area of water.slice(0, 2)) {
    const margin = 9;
    const left = Math.max(margin, Math.ceil(area.x / scale));
    const right = Math.min(width - margin, Math.floor((area.x + area.width) / scale));
    const top = Math.max(margin, Math.ceil(area.y / scale));
    const bottom = Math.min(height - margin, Math.floor((area.y + area.height) / scale));
    for (let y = top; y < bottom; y++) {
      for (let x = left; x < right; x++) {
        const pos = y * width + x;
        if (foreground[pos]) continue;
        const level = (4 * gray[pos] + gray[pos - 1] + gray[pos + 1] + gray[pos - width] + gray[pos + width]) / 8;
        const mean = (integral[(y + 7) * stride + x + 7] - integral[(y + 7) * stride + x - 6] -
          integral[(y - 6) * stride + x + 7] + integral[(y - 6) * stride + x - 6]) / 169;
        const contrast = mean - level;
        if (contrast < 3.4 || contrast > 40) continue;
        foreground[pos] = Math.round(contrast);
        marks.push(pos);
        let count = 0, strength = 0;
        for (const ref of references) {
          if (x < ref.left + 1 || x >= ref.right - 1 || y < ref.top + 1 || y >= ref.bottom - 1) continue;
          const q = pos + ref.offset, levels = ref.gray;
          const old = (4 * levels[q] + levels[q - 1] + levels[q + 1] + levels[q - width] + levels[q + width]) / 8;
          const residual = old - ref.brightness - level;
          if (residual >= 2.4) {
            count++;
            strength += residual;
          }
        }
        if (count >= 2) temporal[pos] = Math.max(1, Math.round(Math.min(24, strength / count)));
      }
    }
  }
  const results = [];
  for (const seed of marks) {
    if (!foreground[seed]) continue;
    const component = [seed];
    let moving = 0, weight = 0, sum = 0;
    let left = width, top = height, right = 0, bottom = 0;
    let xx = 0, yy = 0, xy = 0, mx = 0, my = 0;
    for (let i = 0; i < component.length; i++) {
      const pixel = component[i];
      const signal = foreground[pixel];
      if (!signal) continue;
      foreground[pixel] = 0;
      const x = pixel % width, y = Math.floor(pixel / width);
      sum++;
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
      mx += x;
      my += y;
      xx += x * x;
      yy += y * y;
      xy += x * y;
      if (temporal[pixel]) {
        moving++;
        weight += Math.min(signal, temporal[pixel]);
      }
      for (const p of [pixel - 1, pixel + 1, pixel - width, pixel + width]) if (foreground[p]) component.push(p);
    }
    if (sum < 6 || sum > 145 || moving < 4 || moving < sum * .28) continue;
    const span = Math.max(right - left + 1, bottom - top + 1);
    if (span < 5 || span > 29) continue;
    const x = mx / sum, y = my / sum;
    const a = xx / sum - x * x, b = xy / sum - x * y, c = yy / sum - y * y;
    const spread = Math.hypot(a - c, 2 * b);
    const major = (a + c + spread) / 2, minor = Math.max(0, (a + c - spread) / 2);
    if (major < 2 || minor / major > .47) continue;
    const score = weight / moving * Math.min(6, Math.sqrt(major)) * Math.sqrt(moving / sum);
    results.push({ score, point: { x, y }, region: {
      x: (left - 2) * scale, y: (top - 2) * scale,
      width: (right - left + 5) * scale, height: (bottom - top + 5) * scale,
    } });
  }
  return results.sort((a, b) => b.score - a.score);
}

async function proposeSubtleWaterMotion(frame, aligned, bitmap, water, assisted = false) {
  const hints = rankSubtleWaterMotion(frame, aligned, bitmap, water).slice(0, 3);
  const result = [];
  for (const { point, region } of hints) {
    const broad = tileAround(frame, bitmap, point, 320);
    const close = tileAround(frame, bitmap, point, 224);
    const agrees = box => iou(region, box) >= .30 && Math.max(box.width, box.height) <= 80;
    const initial = (await detect(bitmap, broad, stages.larvas, assisted ? .18 : .235, 'contrast')).filter(agrees);
    if (!initial.length) continue;
    const secondary = (await detect(bitmap, close, stages.larvas, assisted ? .145 : .17, 'contrast')).filter(agrees);
    for (const box of initial.filter(box => secondary.some(other => iou(box, other) >= .4))) {
      result.push({ ...box, region: broad, nearMotionBody: true });
      result.push(...secondary.filter(other => iou(box, other) >= .4)
        .map(other => ({ ...other, region: close, nearMotionBody: true })));
    }
  }
  return result;
}

function movingTiles(frame, aligned, bitmap, sample) {
  if (!aligned.length) return [];
  const { width, height, gray } = frame;
  const margin = 7;
  const references = motionReferences(aligned, width, height);
  const cols = Math.floor((width - 2 * margin) / 2);
  const rows = Math.floor((height - 2 * margin) / 2);
  if (cols < 4 || rows < 4) return [];

  const foreground = new Uint8Array(cols * rows);
  const strength = new Float32Array(cols * rows);
  const scale = bitmap.width / width;
  const offsets = [-7, 7, -7 * width, 7 * width, -4 - 4 * width, 4 + 4 * width, -4 + 4 * width, 4 - 4 * width];
  for (let y = 0; y < rows; y++) {
    const py = margin + 2 * y;
    for (let x = 0; x < cols; x++) {
      const px = margin + 2 * x;
      const p = py * width + px;
      let surroundings = 0;
      for (const offset of offsets) surroundings += gray[p + offset];
      const contrast = surroundings / offsets.length - gray[p];
      if (contrast < 8) continue;
      const index = y * cols + x;
      foreground[index] = 1;
      for (const ref of references) {
        if (px < ref.left || px >= ref.right || py < ref.top || py >= ref.bottom) continue;
        const q = p + ref.offset;
        const levels = ref.gray;
        const prior = Math.min(levels[q], levels[q - 1], levels[q + 1], levels[q - width], levels[q + width]);
        strength[index] = Math.max(strength[index], Math.min(contrast, prior - ref.brightness - gray[p]));
      }
    }
  }

  const regions = [];
  const compactRegions = [];
  for (let seed = 0; seed < foreground.length; seed++) {
    if (!foreground[seed]) continue;
    const component = [seed];
    foreground[seed] = 0;
    let left = cols, right = 0, top = rows, bottom = 0;
    let xSum = 0, ySum = 0, xx = 0, xy = 0, yy = 0, moving = 0, signal = 0;
    for (let index = 0; index < component.length; index++) {
      const p = component[index], x = p % cols, y = Math.floor(p / cols);
      left = Math.min(left, x); right = Math.max(right, x);
      top = Math.min(top, y); bottom = Math.max(bottom, y);
      xSum += x; ySum += y; xx += x * x; xy += x * y; yy += y * y;
      if (strength[p] >= 9) {
        moving++;
        signal += Math.min(32, strength[p]);
      }
      for (let yy = Math.max(0, y - 1); yy <= Math.min(rows - 1, y + 1); yy++) {
        for (let xx = Math.max(0, x - 1); xx <= Math.min(cols - 1, x + 1); xx++) {
          const neighbor = yy * cols + xx;
          if (!foreground[neighbor]) continue;
          foreground[neighbor] = 0;
          component.push(neighbor);
        }
      }
    }
    const count = component.length, span = Math.max(right - left + 1, bottom - top + 1);
    if (count < 5 || count > 600 || span < 4 || span > 52 || moving < 3 || moving / count < .2) continue;
    const x = xSum / count, y = ySum / count;
    const a = xx / count - x * x, b = xy / count - x * y, c = yy / count - y * y;
    const spread = Math.hypot(a - c, 2 * b);
    const major = (a + c + spread) / 2, minor = Math.max(0, (a + c - spread) / 2);
    const point = { x: margin + 2 * x, y: margin + 2 * y };
    if (sample && count <= 70 && moving / count >= .65) {
      const radius = Math.max(6, span * 1.3);
      const anchor = {
        x: Math.max(0, (point.x - radius) * scale),
        y: Math.max(0, (point.y - radius) * scale),
        width: 2 * radius * scale, height: 2 * radius * scale,
      };
      const score = signal / count * Math.min(6, Math.sqrt(moving));
      compactRegions.push({ point, anchor, score });
    }
    if (major < 3 || minor / major > .36) continue;

    // Mantém contexto em torno de corpos grandes e aproxima alvos pequenos.
    const side = Math.max(320, Math.min(960, Math.round(15 * span * bitmap.width / width / 32) * 32));
    const tile = tileAround(frame, bitmap, point, side);
    const score = signal / moving * Math.min(10, Math.sqrt(major)) * Math.sqrt(moving / count);
    regions.push({ tile, point, score, span });
  }
  regions.sort((a, b) => b.score - a.score);
  if (sample && aligned.length === 1) {
    sample.movementCandidates = regions.slice(0, 8).map(({ point, span }) => ({ point, span: span * scale }));
  }
  compactRegions.sort((a, b) => b.score - a.score);
  const ranked = regions.map(item => item.tile);
  if (compactRegions.length) {
    const shortlist = compactRegions.slice(0, 12);
    for (const { point, anchor } of shortlist) {
      const motion = larvaMotion.filter(bitmap, [anchor], frame.time, frame.generation, null, true, sample, 2);
      if (!motion.boxes.length) continue;
      // O recorte aberto preserva contexto, mas reduz os corpos menores na entrada do modelo.
      const side = Math.max(anchor.width, anchor.height) * inputSize / 800 < 32 ? 320 : 800;
      ranked.unshift({ ...tileAround(frame, bitmap, point, side), anchor });
      break;
    }
  }
  const first = ranked[0];
  if (!first) return [];
  const second = ranked.find(tile => iou(tile, first) < .5);
  const primary = second ? [first, second] : [first];
  if (sample) {
    const detail = [];
    const ordered = [...compactRegions.slice(0, 10), ...regions.slice(0, 12)];
    for (const { point, anchor, span } of ordered) {
      const nativeSpan = anchor?.width ?? span * bitmap.width / width;
      const side = Math.max(224, Math.min(416, Math.round(nativeSpan * 6.5 / 32) * 32));
      const tile = tileAround(frame, bitmap, point, side);
      if (detail.some(other => iou(tile, other) >= .35)) continue;
      const probe = { x: point.x * bitmap.width / width, y: point.y * bitmap.height / height, width: 0, height: 0 };
      if (primary.some(other => containsCenter(other, probe) && other.width <= tile.width * 1.42)) continue;
      detail.push(tile);
      if (detail.length === 4) break;
    }
    sample.detail = detail;
  }
  return primary;
}

async function corroborateMovingWaterRegions(bitmap, full, sample, water) {
  const detectedWater = water.filter(area => area.score >= .36 &&
    area.width * area.height >= full.width * full.height * .10);
  const motion = sample.movementCandidates ?? [];
  if (!detectedWater.length || !motion.length || sample.references.length < 2 || sample.aligned.length !== 1) return [];
  const { shift } = sample.aligned[0];
  if (shift.error > 3.25 || Math.max(Math.abs(shift.dx), Math.abs(shift.dy)) < .65 * sceneSearchRadius) return [];
  const hints = [];
  for (const { point, span } of motion.slice(0, 3)) {
    const anchor = tileAround(sample.frame, bitmap, point, Math.min(104, Math.max(38, Math.round(span * 2.2))));
    if (!detectedWater.some(area => containsCenter(area, anchor))) continue;
    const center = { x: point.x * bitmap.width / sample.frame.width, y: point.y * bitmap.height / sample.frame.height };
    const near = tileAround(full, bitmap, center, 448);
    const close = (await detect(bitmap, near, stages.larvas, .19))
      .filter(box => containsCenter(anchor, box) && hasLarvaSurface(bitmap, box, detectedWater, true));
    if (!close.length) continue;
    const far = tileAround(full, bitmap, center, 640);
    const wide = (await detect(bitmap, far, stages.larvas, .19))
      .filter(box => containsCenter(anchor, box) && hasLarvaSurface(bitmap, box, detectedWater, true));
    for (const focused of close) {
      const matching = wide.find(box => iou(focused, box) >= .38 && Math.max(focused.score, box.score) >= .29);
      if (!matching) continue;
      hints.push({ ...focused, region: near }, { ...matching, region: far });
      break;
    }
  }
  return hints;
}

async function detectZoom(bitmap, tile, zoomScore) {
  const boxes = await detect(bitmap, tile, stages.larvas, tile.anchor ? Math.min(zoomScore, .15) : zoomScore);
  if (!tile.anchor) return boxes;
  return boxes.flatMap(box => {
    const overlap = intersection(box, tile.anchor);
    const confirmed = containsCenter(tile.anchor, box) &&
      overlap >= Math.min(box.width * box.height, tile.anchor.width * tile.anchor.height) * .5;
    if (confirmed) return [{ ...box, motionVerified: true }];
    return box.score >= zoomScore ? [box] : [];
  });
}

function recentAreas(scan, sample, bitmap) {
  const cached = scan.water;
  if (!cached || sample.frame.time - cached.frame.time > recordedWaterLifetime) return null;
  const aligned = sample.aligned.find(item => item.old === cached.frame);
  const shift = aligned?.shift ?? alignScene(sample.frame, [cached.frame])[0]?.shift;
  if (!shift || shift.error > 6) return null;
  const dx = shift.dx * bitmap.width / sample.frame.width;
  const dy = shift.dy * bitmap.height / sample.frame.height;
  const project = box => {
    const x = Math.max(0, box.x - dx), y = Math.max(0, box.y - dy);
    const right = Math.min(bitmap.width, box.x + box.width - dx);
    const bottom = Math.min(bitmap.height, box.y + box.height - dy);
    return right > x && bottom > y ? [{ ...box, x, y, width: right - x, height: bottom - y }] : [];
  };
  return { areas: cached.areas.flatMap(project), closeup: cached.closeup.flatMap(project) };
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

function closestContour(contrast, cols, rows, cutoff, cx, cy, maxDistance, minPixels = 6, axis) {
  const visited = new Uint8Array(cols * rows);
  let best, bestDistance = maxDistance, bestScore = Infinity;
  for (let index = 0; index < contrast.length; index++) {
    if (visited[index] || contrast[index] < cutoff) continue;
    const pixels = [index];
    let xSum = 0, ySum = 0, axialLow = Infinity, axialHigh = -Infinity;
    let clipped = false;
    visited[index] = 1;
    for (let head = 0; head < pixels.length; head++) {
      const point = pixels[head];
      const x = point % cols, y = Math.floor(point / cols);
      xSum += x;
      ySum += y;
      if (axis) {
        const along = axis === 'vertical' ? y : x;
        axialLow = Math.min(axialLow, along);
        axialHigh = Math.max(axialHigh, along);
      }
      clipped ||= x === 0 || x === cols - 1 || y === 0 || y === rows - 1;
      for (let yy = Math.max(0, y - 1); yy <= Math.min(rows - 1, y + 1); yy++) {
        for (let xx = Math.max(0, x - 1); xx <= Math.min(cols - 1, x + 1); xx++) {
          const neighbor = yy * cols + xx;
          if (visited[neighbor] || contrast[neighbor] < cutoff) continue;
          visited[neighbor] = 1;
          pixels.push(neighbor);
        }
      }
    }
    const x = xSum / pixels.length, y = ySum / pixels.length;
    const distance = Math.hypot(x - cx, y - cy);
    if (clipped || pixels.length < minPixels || distance >= (axis ? maxDistance : bestDistance)) continue;
    const score = axis ? .85 * distance - .37 * (axialHigh - axialLow) : distance;
    if (score >= bestScore) continue;
    best = { pixels, x, y };
    bestDistance = distance;
    bestScore = score;
  }
  return best;
}

function contour(gray, width, rect, { dx, dy }, earlier, valid, detail, axis) {
  const cx = (rect.left + rect.right) / 2 + dx;
  const cy = (rect.top + rect.bottom) / 2 + dy;
  const span = Math.max(rect.right - rect.left, rect.bottom - rect.top);
  const pad = earlier ? Math.min(detail ? 23 : 14, Math.max(5, Math.round(span * (detail ? .42 : .2)))) : 5;
  const left = Math.max((valid?.left ?? 0) + 4, rect.left + dx - pad);
  const top = Math.max((valid?.top ?? 0) + 4, rect.top + dy - pad);
  const cols = Math.min((valid?.right ?? width) - 4, rect.right + dx + pad) - left;
  const rows = Math.min((valid?.bottom ?? gray.length / width) - 4, rect.bottom + dy + pad) - top;
  if (cols < 3 || rows < 3) return null;
  const contrast = new Float32Array(cols * rows);
  let peak = 0;
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const p = (top + y) * width + left + x;
      const edge = axis === 'vertical' ? (gray[p-4]+gray[p+4])/2 :
        axis === 'horizontal' ? (gray[p-4*width]+gray[p+4*width])/2 :
        (gray[p-4] + gray[p+4] + gray[p-4*width] + gray[p+4*width])/4;
      const dark = edge - gray[p];
      contrast[y * cols + x] = dark;
      if (left + x >= rect.left + dx && left + x < rect.right + dx &&
          top + y >= rect.top + dy && top + y < rect.bottom + dy) peak = Math.max(peak, dark);
    }
  }
  const maxDistance = earlier ? pad + 3 : Math.max(5, Math.min(detail ? 12 : 10, span * (detail ? .28 : .2)));
  const minPixels = detail ? 13 : 6;
  let best;
  if (axis) {
    const cutoff = Math.max(3.4, peak * .25);
    const step = axis === 'vertical' ? cols : 1;
    const along = axis === 'vertical' ? rows : cols;
    const across = axis === 'vertical' ? cols : rows;
    const traced = contrast.slice();
    for (let j = 0; j < across; j++) {
      let previous = -1;
      for (let k = 0; k < along; k++) {
        const at = axis === 'vertical' ? j + k * cols : j * cols + k;
        if (contrast[at] < cutoff) continue;
        const gap = k - previous;
        if (previous >= 0 && gap > 1 && gap <= 5) {
          let above = 0;
          for (let i = 1; i < gap; i++) if (contrast[at - i * step] >= 1.5) above++;
          if (above >= (gap - 1) * .66) for (let i = 1; i < gap; i++) traced[at - i * step] = cutoff;
        }
        previous = k;
      }
    }
    best = closestContour(traced, cols, rows, cutoff, cx - left, cy - top, earlier ? maxDistance + 3 : maxDistance,
      Math.max(11, minPixels), axis);
  } else {
    best = closestContour(contrast, cols, rows, Math.max(detail ? 5 : 6, peak * .32),
      cx - left, cy - top, maxDistance, minPixels) ??
      closestContour(contrast, cols, rows, Math.max(10, peak * .55), cx - left, cy - top, maxDistance, minPixels);
  }
  if (!best) return null;

  let xx = 0, xy = 0, yy = 0;
  for (const point of best.pixels) {
    const x = point % cols - best.x, y = Math.floor(point / cols) - best.y;
    xx += x * x;
    xy += x * y;
    yy += y * y;
  }
  const spread = Math.hypot(xx - yy, 2 * xy);
  const major = (xx + yy + spread) / (2 * best.pixels.length);
  const minor = Math.max(0, (xx + yy - spread) / (2 * best.pixels.length));
  const angle = Math.atan2(2 * xy, xx - yy) / 2;
  const c = Math.cos(angle), s = Math.sin(angle);
  let bend = 0;
  for (const point of best.pixels) {
    const x = point % cols - best.x, y = Math.floor(point / cols) - best.y;
    const along = c * x + s * y;
    bend += (c * y - s * x) * along * along;
  }
  return {
    angle,
    x: left + best.x - dx,
    y: top + best.y - dy,
    length: Math.sqrt(major),
    aspect: Math.sqrt(minor / Math.max(major, 1)),
    bend: Math.abs(bend) / (best.pixels.length * Math.max(major, 1) ** 1.5),
    area: best.pixels.length,
  };
}

function contourChanged(current, previous) {
  if (!current || !previous) return false;
  const elongated = outline => outline.length >= 2 && outline.aspect <= .5;
  if (!elongated(current) && !elongated(previous)) return false;
  const areaRatio = current.area / previous.area;
  if (areaRatio < .33 || areaRatio > 3) return false;
  const aspectChange = Math.abs(current.aspect - previous.aspect);
  const bendChange = Math.abs(current.bend - previous.bend);
  const lengthChange = Math.abs(current.length - previous.length) / Math.max(current.length, previous.length);
  return aspectChange >= .22 ||
    (bendChange >= .065 && (aspectChange >= .05 || lengthChange >= .15)) ||
    (lengthChange >= .32 && (bendChange >= .025 || aspectChange >= .07));
}

function brightnessQuantile(frame, left, top, right, bottom, quantile) {
  const { width, height, gray } = frame;
  if (left < 0 || top < 0 || right > width || bottom > height || left >= right || top >= bottom) return null;
  const values = [];
  const step = Math.max(1, Math.floor(Math.max(right - left, bottom - top) / 24));
  for (let y = top; y < bottom; y += step) {
    for (let x = left; x < right; x += step) values.push(gray[y * width + x]);
  }
  values.sort((a, b) => a - b);
  return values[Math.floor((values.length - 1) * quantile)];
}

function onReflectionEdge(frame, { left, top, right, bottom }) {
  const dx = Math.max(5, Math.floor((right - left) / 5));
  const dy = Math.max(5, Math.floor((bottom - top) / 5));
  const median = (x0, y0, x1, y1) => brightnessQuantile(frame, x0, y0, x1, y1, .5);
  const sides = [
    [median(left - dx - 5, top, left - dx, bottom), median(right + dx, top, right + dx + 5, bottom)],
    [median(left, top - dy - 5, right, top - dy), median(left, bottom + dy, right, bottom + dy + 5)],
  ];
  const body = brightnessQuantile(frame, left, top, right, bottom, .1);
  if (body === null) return false;
  const tiny = Math.max(right - left, bottom - top) <= 12;
  // Uma transição forte nos dois eixos ocupa todo o espaço em que um alvo
  // muito pequeno precisaria se distinguir da borda do reservatório.
  if (tiny && sides.every(([a, b]) => a !== null && b !== null && Math.abs(a - b) >= 38)) return true;
  // Uma borda de reflexo divide o fundo em claro e escuro. Um corpo deve
  // continuar contrastando com o lado escuro antes de ser marcado.
  return sides.some(([a, b]) =>
    a !== null && b !== null && Math.abs(a - b) >= 28 && body >= Math.min(a, b) - 7);
}

function hasSpecularHighlight(frame, { left, top, right, bottom }) {
  const bright = brightnessQuantile(frame, left, top, right, bottom, .90);
  const middle = brightnessQuantile(frame, left, top, right, bottom, .50);
  return bright >= 160 && middle !== null && middle <= 130 && bright - middle >= 65;
}

function hasStationaryOutline(frame, aligned, rect) {
  const outline = contour(frame.gray, frame.width, rect, { dx: 0, dy: 0 }, false);
  if (!outline) return false;
  const stationary = [];
  for (const { old, shift: scene } of aligned) {
    const compared = compareWithScene(frame, old, rect, scene);
    if (!compared || compared.shift.error > 3) continue;
    const { shift, patch } = compared;
    const prior = contour(old.gray, frame.width, rect, shift, true, old.valid);
    if (!prior || prior.area < outline.area * .6 || prior.area > outline.area * 1.65) continue;
    const displacement = Math.hypot(outline.x - prior.x, outline.y - prior.y);
    if ((displacement >= 2 || contourChanged(outline, prior)) && hasLocalChange(frame, old.gray, rect, patch, shift)) {
      return false;
    }
    if (displacement <= 1 && !contourChanged(outline, prior)) stationary.push(old.time);
  }
  return Math.max(...stationary) - Math.min(...stationary) >= .09;
}

function subtleFlex(current, previous) {
  if (!current || !previous || current.length < 3.4 || previous.length < 3 ||
      current.aspect > .44 || previous.aspect > .46) return false;
  const areaRatio = current.area / previous.area;
  return areaRatio >= .60 && areaRatio <= 1.65 &&
    Math.abs(current.aspect - previous.aspect) >= .065 &&
    Math.abs(current.length - previous.length) / Math.max(current.length, previous.length) >= .14 &&
    Math.abs(current.bend - previous.bend) >= .015;
}

function hasConsistentTrajectory(observations, minInterval = .10) {
  return observations.some((first, index) => observations.slice(0, index).some(second => {
    if (Math.abs(first.time - second.time) < minInterval || !(first.pixelChange || second.pixelChange)) return false;
    const firstSpeed = Math.hypot(first.dx, first.dy);
    const secondSpeed = Math.hypot(second.dx, second.dy);
    return Math.min(firstSpeed, secondSpeed) >= .4 * Math.max(firstSpeed, secondSpeed) &&
      first.dx * second.dx + first.dy * second.dy >= .89 * firstSpeed * secondSpeed;
  }));
}

function createLarvaMotion() {
  let canvas;
  let context;
  let history = [];

  function prepare(bitmap, time, generation, reference, earlierReference, intermediateReference) {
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
    for (const ref of [earlierReference, intermediateReference, reference]) {
      if (ref?.bitmap && ref.geracao === generation && time - ref.tempoVideo >= .065 &&
          time - ref.tempoVideo <= (ref === reference ? .35 : .65) &&
          Math.abs(ref.bitmap.width * height / ref.bitmap.height - width) <= 2 &&
          references.every(old => Math.abs(old.time - ref.tempoVideo) >= .02)) {
        references.unshift({ gray: luminance(ref.bitmap, context, width, height), time: ref.tempoVideo });
      }
    }
    history = [...history.slice(-2), frame];
    return { frame, references };
  }

  return {
    reset() { history = []; },
    prepare,

    prepareSkipped(bitmap, time, generation, neighbors) {
      const width = canvas.width, height = canvas.height;
      const frame = { width, height, time, generation, gray: luminance(bitmap, context, width, height) };
      const references = neighbors.filter(ref => ref.bitmap !== bitmap && Math.abs(ref.time - time) >= .065 &&
        Math.abs(ref.time - time) <= .55 && Math.abs(ref.bitmap.width * height / ref.bitmap.height - width) <= 2)
        .sort((a, b) => Math.abs(a.time - time) - Math.abs(b.time - time)).slice(0, 7)
        .map(ref => ({ time: ref.time, gray: luminance(ref.bitmap, context, width, height) }));
      const aligned = alignScene(frame, references, true);
      const recovered = aligned.filter(({ shift }) => shift.recovered);
      const reviewAligned = aligned.filter(({ shift }) => shift.error <= 5.5);
      return { frame, references, aligned, reviewAligned, recovered };
    },

    extend(sample, neighbors) {
      const { width, height, time } = sample.frame;
      const nearby = neighbors.filter(ref => Math.abs(ref.time - time) >= .065 &&
        ref.time >= time - .35 && ref.time <= time + 3 &&
        sample.references.every(old => Math.abs(old.time - ref.time) >= .02) &&
        Math.abs(ref.bitmap.width * height / ref.bitmap.height - width) <= 2)
        .map(ref => ({ time: ref.time, nearby: ref.nearby, gray: luminance(ref.bitmap, context, width, height) }));
      const recovered = sample.recovered ?? [];
      const recoveredTimes = new Set(recovered.map(({ old }) => old.time));
      const recent = [...sample.aligned.filter(({ old }) => !recoveredTimes.has(old.time)), ...recovered];
      sample.reviewAligned = [...recent, ...alignScene(sample.frame, nearby, true)]
        .filter(({ shift }) => shift.error <= 5.5);
      sample.recoveryReferences = [...sample.references, ...nearby];
      const future = nearby.filter(ref => ref.time > time && !ref.nearby);
      const aligned = alignScene(sample.frame, future).filter(({ shift }) => shift.error <= 4.5);
      sample.aligned.push(...aligned);
      sample.references.push(...aligned.map(item => item.old));
    },

    filter(bitmap, boxes, time, generation, reference, recorded = false, sample, requiredPixelChanges = 1,
      detail = false, fullReview = false) {
      const { frame, references } = sample ?? prepare(bitmap, time, generation, reference);
      const { width, height } = frame;
      const aligned = sample?.aligned ?? [];
      const confirmed = [];
      let compared = 0;
      for (const box of boxes) {
        const rect = {
          left: Math.floor(box.x * width / bitmap.width),
          right: Math.ceil((box.x + box.width) * width / bitmap.width),
          top: Math.floor(box.y * height / bitmap.height),
          bottom: Math.ceil((box.y + box.height) * height / bitmap.height),
        };
        if (recorded && box.motionVerified) {
          const { motionVerified, ...detection } = box;
          if (!onReflectionEdge(frame, rect) && !hasSpecularHighlight(frame, rect) && !hasStationaryOutline(frame, aligned, rect)) {
            confirmed.push({ ...detection, movimento: true });
          }
          compared++;
          continue;
        }
        const nearEdge = rect.left <= searchRadius || rect.top <= searchRadius ||
          rect.right >= width - searchRadius || rect.bottom >= height - searchRadius;
        if (rect.right - rect.left < 3 || rect.bottom - rect.top < 3 || (nearEdge && !recorded)) continue;
        const localPatch = nearEdge ? null : background(frame, rect, 12);
        if (!recorded && !localPatch) continue;
        const outline = recorded ? contour(frame.gray, width, rect, { dx: 0, dy: 0 }, false, undefined, detail) : null;
        // Uma partícula pouco resolvida pode parecer se deformar entre dois quadros desalinhados.
        if (fullReview && (!outline || outline.length < 2.4 || outline.aspect > .46)) continue;
        let reliable = false;
        let motionCount = 0;
        let pixelChanges = 0;
        let changedShape = false;
        let cleanTracks = 0;
        let subtle = false;
        let deformationTracks = 0;
        let accepted = false;
        const trajectory = fullReview && detail && box.reviewAgreement && outline?.length >= 3.4 &&
          outline.aspect <= .38 ? [] : null;
        const resized = references.some(old => old.valid);
        for (const old of references) {
          const scene = aligned.find(item => item.old === old)?.shift;
          let patch = localPatch;
          let shift = !old.valid && patch && findShift(old.gray, patch.points, patch.contrast, width);
          if (!shift && scene) {
            const comparison = compareWithScene(frame, old, rect, scene);
            if (!comparison) continue;
            ({ patch, shift } = comparison);
          } else if (shift && Math.max(Math.abs(shift.dx), Math.abs(shift.dy)) > 22) {
            // Um fundo pouco texturizado pode parecer alinhado com um deslocamento incorreto.
            if (scene && Math.hypot(shift.dx - scene.dx, shift.dy - scene.dy) <= 3) {
              const wider = background(frame, rect, 24, overlap(width, height, shift, 1));
              const error = wider && measureShift(old.gray, wider.points, shift.dy * width + shift.dx).error;
              if (!Number.isFinite(error) || error > Math.max(7, wider.contrast * .54)) continue;
            } else {
              const wider = background(frame, rect, 24);
              const verified = wider && findShift(old.gray, wider.points, wider.contrast, width);
              if (!verified || Math.hypot(shift.dx - verified.dx, shift.dy - verified.dy) > 3) continue;
            }
          }
          if (!shift) continue;
          reliable = true;
          const previous = recorded && outline ? contour(old.gray, width, rect, shift, true, old.valid, detail) : null;
          const tracked = previous && previous.area >= outline.area * .33 && previous.area <= outline.area * 3 &&
            Math.hypot(outline.x - previous.x, outline.y - previous.y) >= Math.max(2, outline.length * .3);
          const localChange = hasLocalChange(frame, old.gray, rect, patch, shift);
          const shapeChanged = recorded && contourChanged(outline, previous);
          if (trajectory && previous?.length >= 3.1 && previous.aspect <= .38 && shift.error <= 2.65) {
            const gap = old.time - frame.time;
            const dx = previous.x - outline.x, dy = previous.y - outline.y;
            const displacement = Math.hypot(dx, dy);
            const areaRatio = previous.area / outline.area;
            if (areaRatio >= .55 && areaRatio <= 1.8 && displacement >= 1.55 &&
                displacement <= outline.length * 4 && Math.abs(gap) >= .085) {
              trajectory.push({ time: old.time, dx: dx / gap, dy: dy / gap, pixelChange: localChange });
            }
            if (tracked && shapeChanged) deformationTracks++;
          }
          if (!tracked && !localChange) continue;
          motionCount++;
          if (localChange) pixelChanges++;
          if (recorded) {
            if (detail && tracked && localChange && shift.error <= 3) {
              cleanTracks++;
              subtle ||= subtleFlex(outline, previous);
            }
            // Na reamostragem, poucos pixels podem mudar de forma mesmo num objeto rígido.
            const resolved = !resized || Math.max(outline?.length ?? 0, previous?.length ?? 0) >= 2.4;
            changedShape ||= resolved && shapeChanged;
          }
          // Só um dos intervalos precisa capturar a flexão. O movimento precisa se repetir.
          const hasShapeChange = detail ? cleanTracks >= 2 && (changedShape || subtle) : changedShape;
          if (!recorded || (motionCount >= 2 && hasShapeChange && pixelChanges >= requiredPixelChanges)) {
            accepted = true;
            break;
          }
        }
        // Na pausa, dois recortes concordantes permitem seguir também um corpo com flexão discreta.
        if (trajectory && !accepted) {
          accepted = hasConsistentTrajectory(trajectory) || (deformationTracks >= 2 && pixelChanges > 0);
        }
        if (accepted && (!recorded || box.label !== 'larva' || !onReflectionEdge(frame, rect))) {
          confirmed.push({ ...box, movimento: true });
        }
        if (reliable) compared++;
      }
      return { boxes: confirmed, candidates: boxes.length, compared, hasReference: references.length > 0 };
    },
  };
}

function inspectLarvae(bitmap, boxes, data, recorded, sample, fullReview = false) {
  const result = larvaMotion.filter(bitmap, boxes, data.tempoVideo, data.geracao, data.referencia,
    recorded, sample, 1, false, fullReview);
  if (!recorded || (!fullReview && result.boxes.length >= 8)) return result;
  // Um contorno que sai da caixa apertada pode voltar a ser seguido usando uma margem.
  const { width, height } = sample.frame;
  const expanded = [];
  for (const box of boxes) {
    if (box.score < .24 || result.boxes.some(other => iou(box, other) >= .4)) continue;
    const original = {
      left: Math.floor(box.x * width / bitmap.width), right: Math.ceil((box.x + box.width) * width / bitmap.width),
      top: Math.floor(box.y * height / bitmap.height), bottom: Math.ceil((box.y + box.height) * height / bitmap.height),
    };
    if (onReflectionEdge(sample.frame, original)) continue;
    const px = box.width * .24, py = box.height * .24;
    const x = Math.max(0, box.x - px), y = Math.max(0, box.y - py);
    expanded.push({
      ...box, original: box, x, y,
      width: Math.min(bitmap.width, box.x + box.width + px) - x,
      height: Math.min(bitmap.height, box.y + box.height + py) - y,
    });
    if (!fullReview && expanded.length === 8) break;
  }
  if (!expanded.length) return result;
  const detail = larvaMotion.filter(bitmap, expanded, data.tempoVideo, data.geracao, data.referencia,
    true, sample, 2, true, fullReview);
  result.boxes = suppressDuplicates([
    ...result.boxes, ...detail.boxes.map(box => ({ ...box.original, movimento: true })),
  ], .4, fullReview ? Infinity : 24);
  return result;
}

function atImageEdge(box, bitmap) {
  return Math.min(box.x, box.y, bitmap.width - box.x - box.width, bitmap.height - box.y - box.height) < 14;
}

function reviewBounds(bitmap, frame, box) {
  const scaleX = frame.width / bitmap.width, scaleY = frame.height / bitmap.height;
  return {
    left: Math.max(2, Math.floor(box.x * scaleX)),
    right: Math.min(frame.width - 2, Math.ceil((box.x + box.width) * scaleX)),
    top: Math.max(2, Math.floor(box.y * scaleY)),
    bottom: Math.min(frame.height - 2, Math.ceil((box.y + box.height) * scaleY)),
  };
}

function potentialSmallMotion(bitmap, box, sample) {
  const { frame } = sample;
  const rect = reviewBounds(bitmap, frame, box);
  let changed = 0;
  for (const { old, shift: scene } of sample.reviewAligned ?? sample.aligned) {
    const comparison = compareWithScene(frame, old, rect, scene);
    if (!comparison || comparison.shift.error > 3.8) continue;
    const { shift, patch } = comparison;
    if (hasLocalChange(frame, old.gray, rect, patch, shift) && ++changed >= 2) return true;
  }
  return false;
}

function followsFrameEdge(observations) {
  // Perto da borda, o corpo pode sair da imagem no quadro seguinte.
  const clear = observations.filter(item => item.recovered && item.error <= 3.6 && item.move >= 3.2);
  return clear.some((first, index) => clear.slice(0, index).some(second => {
    if (Math.abs(first.time - second.time) < .027 || !(first.pixelChange || second.pixelChange)) return false;
    const speed = Math.max(Math.hypot(first.dx, first.dy), Math.hypot(second.dx, second.dy));
    return Math.hypot(first.dx - second.dx, first.dy - second.dy) <= speed * .45;
  }));
}

function hasRecoveredFlex(motion, flex, time) {
  // A flexão pode ficar visível depois, enquanto a troca de pixels se destaca antes.
  return motion.some(reference => reference.recovered && reference.pixelChange && reference.error <= 3.6 &&
    flex.some((first, index) => first.recovered && (first.time - time) * (reference.time - time) < 0 &&
      flex.slice(0, index).some(second => {
        if (!second.recovered || (second.time - time) * (reference.time - time) >= 0 ||
            Math.abs(first.time - second.time) < .032) return false;
        const a = Math.hypot(first.dx, first.dy);
        const b = Math.hypot(second.dx, second.dy);
        return Math.min(a, b) >= .4 * Math.max(a, b) && first.dx * second.dx + first.dy * second.dy >= .90 * a * b;
      })));
}

function fineContrast(gray, width, i) {
  return (gray[i - 4] + gray[i + 4] + gray[i - 4 * width] + gray[i + 4 * width] +
    gray[i - 3 - 3 * width] + gray[i - 3 + 3 * width] + gray[i + 3 - 3 * width] + gray[i + 3 + 3 * width]) / 8 - gray[i];
}

function compareTexture(frame, old, rect, scene, radius = 2) {
  const { width, height, gray } = frame;
  const margin = 8;
  const bounds = overlap(width, height, scene, margin);
  if (old.valid) {
    bounds.left = Math.max(bounds.left, old.valid.left + margin - scene.dx);
    bounds.top = Math.max(bounds.top, old.valid.top + margin - scene.dy);
    bounds.right = Math.min(bounds.right, old.valid.right - margin - scene.dx);
    bounds.bottom = Math.min(bounds.bottom, old.valid.bottom - margin - scene.dy);
  }
  const patch = background(frame, rect, 20, bounds, 2) ?? background(frame, rect, 34, bounds, 1.2);
  if (!patch || rect.left <= bounds.left || rect.top <= bounds.top || rect.right >= bounds.right || rect.bottom >= bounds.bottom) return null;
  const points = patch.points.map(({ index }) => ({ index, baseline: fineContrast(gray, width, index) }));
  let best;
  for (let dy = scene.dy - radius; dy <= scene.dy + radius; dy++) {
    for (let dx = scene.dx - radius; dx <= scene.dx + radius; dx++) {
      let error = 0, structure = 0;
      const offset = dy * width + dx;
      for (const { index, baseline } of points) {
        error += Math.min(12, Math.abs(fineContrast(old.gray, width, index + offset) - baseline));
        structure += Math.abs(baseline);
      }
      error /= points.length;
      structure /= points.length;
      const cost = error + .10 * Math.hypot(dx - scene.dx, dy - scene.dy);
      if (error > Math.max(1.9, Math.min(3.7, structure * .70)) || (structure < 1.45 && scene.error > 4.4)) continue;
      if (!best || cost < best.cost) {
        best = { shift: { dx, dy, ...measureShift(old.gray, patch.points, offset) }, patch, normalizedError: error, cost };
      }
    }
  }
  return best?.shift.error <= 8.5 && Math.abs(best.shift.brightness) <= 24 ? best : null;
}

function hasNarrowContrastTrack(frame, old, rect, shift, outline, previous) {
  const { width, height, gray } = frame;
  const offset = shift.dy * width + shift.dx;
  const bounds = overlap(width, height, shift, 5);
  if (old.valid) {
    bounds.left = Math.max(bounds.left, old.valid.left + 5 - shift.dx);
    bounds.top = Math.max(bounds.top, old.valid.top + 5 - shift.dy);
    bounds.right = Math.min(bounds.right, old.valid.right - 5 - shift.dx);
    bounds.bottom = Math.min(bounds.bottom, old.valid.bottom - 5 - shift.dy);
  }
  const padding = Math.max(3, Math.min(9, Math.round(Math.max(outline.length, previous.length))));
  const left = Math.max(bounds.left, rect.left - padding), right = Math.min(bounds.right, rect.right + padding);
  const top = Math.max(bounds.top, rect.top - padding), bottom = Math.min(bounds.bottom, rect.bottom + padding);
  const ax = Math.cos(outline.angle), ay = Math.sin(outline.angle);
  const bx = Math.cos(previous.angle), by = Math.sin(previous.angle);
  let growth = 0, shrink = 0, gx = 0, gy = 0, sx = 0, sy = 0;
  for (let y = top; y < bottom; y++) {
    for (let x = left; x < right; x++) {
      const ux = x - outline.x, uy = y - outline.y;
      const vx = x - previous.x, vy = y - previous.y;
      const atNew = Math.abs(ux * ax + uy * ay) <= Math.max(5, outline.length * 2.1) &&
        Math.abs(-ux * ay + uy * ax) <= Math.max(2.3, outline.length * outline.aspect * 2.5);
      const atOld = Math.abs(vx * bx + vy * by) <= Math.max(5, previous.length * 2.1) &&
        Math.abs(-vx * by + vy * bx) <= Math.max(2.3, previous.length * previous.aspect * 2.5);
      if (!atNew && !atOld) continue;
      const i = y * width + x;
      const after = fineContrast(gray,width,i), before = fineContrast(old.gray,width,i + offset);
      const difference = after - before;
      if (atNew && difference >= 4.5 && after >= 5.5) {
        growth++;gx += x;gy += y;
      }
      if (atOld && difference <= -4.5 && before >= 5.5) {
        shrink++;sx += x;sy += y;
      }
    }
  }
  const min = Math.max(3, Math.min(14, Math.round(.11 * Math.min(outline.area, previous.area))));
  if (growth < min || shrink < min || Math.max(growth,shrink) > Math.min(growth,shrink) * 5) return false;
  const dx = outline.x - previous.x, dy = outline.y - previous.y, movement = Math.hypot(dx,dy);
  const px = gx / growth - sx / shrink, py = gy / growth - sy / shrink;
  const difference = Math.hypot(px,py);
  return difference >= 1.65 && difference <= movement * 3.6 + 3 &&
    (dx * px + dy * py) >= .54 * movement * difference;
}

function touchesConnectedBoundary(frame, rect) {
  const { width, height, gray } = frame;
  const extent = Math.max(rect.right - rect.left, rect.bottom - rect.top);
  if (extent < 14) return false;
  const margin = Math.min(67, Math.max(18, Math.round(extent * .8)));
  const x0 = Math.max(6, rect.left - margin), y0 = Math.max(6, rect.top - margin);
  const right = Math.min(width - 6, rect.right + margin), bottom = Math.min(height - 6, rect.bottom + margin);
  if (x0 >= rect.left || y0 >= rect.top || right <= rect.right || bottom <= rect.bottom) return false;

  // Compara a linha escura com a luminância local, sem depender da cor do rejunte.
  const cols = right - x0, rows = bottom - y0;
  const stride = cols + 13;
  const integral = new Uint32Array(stride * (rows + 13));
  for (let y = 0; y < rows + 12; y++) {
    let sum = 0;
    for (let x = 0; x < cols + 12; x++) {
      sum += gray[(y0 - 6 + y) * width + x0 - 6 + x];
      const i = (y + 1) * stride + x + 1;
      integral[i] = integral[i - stride] + sum;
    }
  }
  const left = rect.left - x0, top = rect.top - y0;
  const endX = rect.right - x0, endY = rect.bottom - y0;
  const contrast = new Float32Array(cols * rows);
  const core = [];
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const i = y * stride + x;
      const average = (integral[i + 13 * stride + 13] - integral[i + 13 * stride] -
        integral[i + 13] + integral[i]) / 169;
      const dark = average - gray[(y0 + y) * width + x0 + x];
      contrast[y * cols + x] = dark;
      if (x >= left && x < endX && y >= top && y < endY) core.push(dark);
    }
  }
  core.sort((a, b) => a - b);
  const cutoff = Math.max(4, core[Math.floor((core.length - 1) * .9)] * .27);
  const visited = new Uint8Array(cols * rows);
  const neededReach = Math.max(9, Math.round(extent * .23));
  let best;
  for (let y = top + 2; y < endY - 2; y++) {
    for (let x = left + 2; x < endX - 2; x++) {
      const start = y * cols + x;
      if (visited[start] || contrast[start] < cutoff) continue;
      visited[start] = 1;
      const connected = [start];
      let inside = 0;
      let minX = x, minY = y, maxX = x, maxY = y;
      for (let head = 0; head < connected.length; head++) {
        const i = connected[head], px = i % cols, py = Math.floor(i / cols);
        if (px >= left + 2 && px < endX - 2 && py >= top + 2 && py < endY - 2) inside++;
        minX = Math.min(minX, px); maxX = Math.max(maxX, px);
        minY = Math.min(minY, py); maxY = Math.max(maxY, py);
        for (let ny = Math.max(0, py - 1); ny <= Math.min(rows - 1, py + 1); ny++) {
          for (let nx = Math.max(0, px - 1); nx <= Math.min(cols - 1, px + 1); nx++) {
            const j = ny * cols + nx;
            if (visited[j] || contrast[j] < cutoff) continue;
            visited[j] = 1;
            connected.push(j);
          }
        }
      }
      if (inside > (best?.inside ?? 0)) {
        const reach = [left - minX, top - minY, maxX + 1 - endX, maxY + 1 - endY];
        best = { inside, area: connected.length, sides: reach.filter(length => length >= neededReach).length };
      }
    }
  }
  // Uma junção continua em pelo menos três lados e ocupa sobretudo o entorno.
  return Boolean(best && best.inside >= 7 && best.sides >= 3 && best.inside < .26 * best.area);
}

function fitLocalRigidity(frame, old, rect, shift) {
  const { width, height, gray } = frame;
  const bounds = overlap(width, height, shift, 9);
  if (old.valid) {
    bounds.left = Math.max(bounds.left, old.valid.left - shift.dx + 9);
    bounds.top = Math.max(bounds.top, old.valid.top - shift.dy + 9);
    bounds.right = Math.min(bounds.right, old.valid.right - shift.dx - 9);
    bounds.bottom = Math.min(bounds.bottom, old.valid.bottom - shift.dy - 9);
  }
  const fill = background(frame, rect, 12, bounds, 3);
  const check = background(frame, rect, 22, bounds, 3);
  if (!fill || !check) return null;
  const cx = (rect.left + rect.right - 1) / 2;
  const cy = (rect.top + rect.bottom - 1) / 2;
  const points = (sample, id) => sample.points.map(({ index, value }) => ({
    x: index % width - cx,
    y: Math.floor(index / width) - cy,
    value,
  })).filter((_, i) => i % 4 !== id);
  let fit = points(fill, 2);
  let validation = points(check, 1);
  if (fit.length < 28 || validation.length < 28) {
    // Redistribui as amostras no entorno que segue visível. A validacão usa
    // uma faixa fora da região que foi usada para encontrar a transformação.
    fit = [];
    validation = [];
    const step = Math.max(3,Math.round(Math.min(rect.right-rect.left,rect.bottom-rect.top)/7));
    for (let y = Math.max(bounds.top,rect.top - 22); y < Math.min(bounds.bottom,rect.bottom + 22); y += step) {
      for (let x = Math.max(bounds.left,rect.left - 22); x < Math.min(bounds.right,rect.right + 22); x += step) {
        const reach = Math.max(rect.left-x,x-rect.right+1,rect.top-y,y-rect.bottom+1);
        if (reach < 4) continue;
        const ring = reach <= 12 ? fit : validation;
        ring.push({ x:x-cx,y:y-cy,value:gray[y*width+x] });
      }
    }
  }
  if (fit.length < 28 || validation.length < 28) return null;

  function intensity(x, y) {
    const ix = Math.floor(x), iy = Math.floor(y), i = iy * width + ix;
    const fx = x - ix, fy = y - iy;
    const a = old.gray[i] + (old.gray[i + 1] - old.gray[i]) * fx;
    const b = old.gray[i + width] + (old.gray[i + width + 1] - old.gray[i + width]) * fx;
    return a + (b - a) * fy;
  }
  function evaluate(samples, transform) {
    const { x, y, s, angle } = transform;
    const a = s * Math.cos(angle), b = s * Math.sin(angle);
    let sum = 0, squared = 0, raw = 0, rawSquared = 0;
    for (const point of samples) {
      const ox = x + a * point.x - b * point.y, oy = y + b * point.x + a * point.y;
      if (ox < (old.valid?.left ?? 0) || oy < (old.valid?.top ?? 0) ||
          ox >= (old.valid?.right ?? width) - 1 || oy >= (old.valid?.bottom ?? height) - 1) {
        return { loss: Infinity, contrast: 0, bias: 0 };
      }
      const delta = intensity(ox, oy) - point.value;
      sum += delta;
      squared += delta * delta;
      raw += point.value;
      rawSquared += point.value * point.value;
    }
    const n = samples.length;
    return { bias: sum / n, loss: Math.sqrt(Math.max(0, squared / n - (sum / n) ** 2)),
      contrast: Math.sqrt(Math.max(0, rawSquared / n - (raw / n) ** 2)) };
  }
  let best;
  const localX = cx + shift.dx, localY = cy + shift.dy;
  function search(x, y, s, angle) {
    if (Math.abs(x - localX) > 3 || Math.abs(y - localY) > 3 || Math.abs(s - 1) > .06 ||
        Math.abs(angle) > .075) return;
    const shape = { x, y, s, angle };
    const measure = evaluate(fit, shape);
    const cost = measure.loss + .06 * Math.hypot(x - localX, y - localY) +
      .4 * Math.abs(angle) + .4 * Math.abs(s - 1);
    if (!best || cost < best.cost) best = { ...shape, cost };
  }
  for (const [xy,zoom,rotate] of [[1,.035,.045],[.5,.015,.019],[.25,.008,.01]]) {
    const from = best ?? { x: localX, y: localY, s: 1, angle: 0 };
    for (let sy = -1; sy <= 1; sy++) for (let sx = -1; sx <= 1; sx++) {
      search(from.x + sx * xy, from.y + sy * xy, from.s, from.angle);
    }
    const center = best;
    for (let ss = -1; ss <= 1; ss++) for (let sa = -1; sa <= 1; sa++) {
      search(center.x, center.y, center.s + ss * zoom, center.angle + sa * rotate);
    }
  }
  const ring = evaluate(validation, best);
  if (ring.contrast < 3 || !Number.isFinite(ring.loss) || ring.loss > Math.max(3.2, .28 * ring.contrast) ||
      Math.abs(ring.bias) > 24) return null;
  const core = [], dark = [];
  let allPixels = 0, allDark = 0;
  const step = Math.max(1, Math.floor(Math.max(rect.right - rect.left,rect.bottom - rect.top) / 25));
  for (let y = rect.top + 1; y < rect.bottom - 1; y += step) {
    for (let x = rect.left + 1; x < rect.right - 1; x += step) {
      const i = y * width + x;
      const onBody = Math.min(x, y, width - x - 1, height - y - 1) >= 4 &&
        fineContrast(gray, width, i) >= 3.5;
      allPixels++;
      if (onBody) allDark++;
      if (x < bounds.left || y < bounds.top || x >= bounds.right || y >= bounds.bottom) continue;
      const at = { x: x - cx, y: y - cy, value: gray[i] };
      core.push(at);
      if (onBody) dark.push(at);
    }
  }
  if (core.length < Math.max(30, .82 * allPixels) || dark.length < Math.max(9, .82 * allDark)) return null;
  const all = evaluate(core, best);
  const body = evaluate(dark, best);
  if (all.contrast < 4 || !Number.isFinite(all.loss) || !Number.isFinite(body.loss) || body.contrast < 3) return null;
  return { ring, all, body, fitSamples:fit.length, validationSamples:validation.length, time:old.time, corePixels:core.length, darkPixels:dark.length, coverage:core.length / allPixels, bodyCoverage:dark.length / allDark };
}
function crossesStrongSurfaceBoundary(frame, rect) {
  const { width, height, gray } = frame;
  const w = rect.right - rect.left, h = rect.bottom - rect.top;
  const extent = Math.max(w, h);
  const cx = (rect.left + rect.right) / 2, cy = (rect.top + rect.bottom) / 2;
  const requiredOutside = Math.max(7, Math.round(extent * .25));
  const maxOffset = .42 * Math.min(w, h);
  for (let angle = 0; angle < Math.PI; angle += Math.PI / 30) {
    const dx = Math.cos(angle), dy = Math.sin(angle);
    for (let shift = -maxOffset; shift <= maxOffset; shift += 2) {
      const ox = cx - dy * shift, oy = cy + dx * shift;
      const cells = [];
      let first = Infinity, end = -Infinity;
      for (let p = -extent * 1.15; p <= extent * 1.15; p += 2) {
        const x = ox + p * dx, y = oy + p * dy;
        if (x < 8 || x >= width - 8 || y < 8 || y >= height - 8) continue;
        cells.push({ x, y, p });
        if (x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom) {
          first = Math.min(first, p);
          end = Math.max(end, p);
        }
      }
      if (end - first < 8) continue;
      for (const radius of [5, 7]) {
        const totals = [0, 0, 0], rise = [0, 0, 0], fall = [0, 0, 0];
        for (const { x, y, p } of cells) {
          const ahead = Math.round(y + radius * dx) * width + Math.round(x - radius * dy);
          const behind = Math.round(y - radius * dx) * width + Math.round(x + radius * dy);
          const delta = gray[ahead] - gray[behind];
          const side = p < first ? 0 : p > end ? 2 : 1;
          totals[side]++;
          if (delta >= 33) rise[side]++;
          if (delta <= -33) fall[side]++;
        }
        if (totals[0] < requiredOutside || totals[1] < 5 || totals[2] < requiredOutside) continue;
        if (rise.every((count, i) => count >= totals[i] * .72) ||
            fall.every((count, i) => count >= totals[i] * .72)) return true;
      }
    }
  }
  return false;
}

function followsRigidBackground(frame, rect, comparisons) {
  const nearby = comparisons.filter(({ old }) => Math.abs(old.time - frame.time) <= .65)
    .sort((first, second) => Math.abs(first.old.time - frame.time) - Math.abs(second.old.time - frame.time))
    .slice(0, 8);
  const fits = nearby.map(({ old, match }) => fitLocalRigidity(frame, old, rect, match.shift)).filter(Boolean);
  const closeFits = fits.filter(({ time }) => Math.abs(time - frame.time) <= .27);
  const unchanged = closeFits.filter(({ ring, all, body }) =>
    all.loss <= .24 * all.contrast && body.loss <= .42 * body.contrast &&
      Math.abs(body.bias - ring.bias) <= 5);
  const changed = fits.filter(({ all, body }) => all.loss >= .4 * all.contrast && body.loss >= .5 * body.contrast);
  const repeated = items => items.some((first, index) =>
    items.slice(0, index).some(second => Math.abs(first.time - second.time) >= .09));
  if (unchanged.length >= Math.max(2, Math.ceil(closeFits.length * .66)) &&
      changed.length <= 1 && repeated(unchanged)) return true;
  // Uma transição muito forte que atravessa os dois lados da caixa é textura
  // de superfície se o corpo também mantém sua forma nas referências válidas.
  if (changed.length !== 0 || closeFits.length < 2) return false;
  const steadyBoundary = closeFits.filter(({ ring, all, body }) => all.loss <= .32 * all.contrast &&
    body.loss <= .44 * body.contrast && Math.abs(body.bias - ring.bias) <= 5);
  return steadyBoundary.length >= Math.max(2, Math.ceil(closeFits.length * .66)) &&
    repeated(steadyBoundary) && crossesStrongSurfaceBoundary(frame, rect);
}

function hasDarkBodyContrast(frame, rect) {
  const bounds = { left: 2, top: 2, right: frame.width - 2, bottom: frame.height - 2 };
  const rim = background(frame, rect, 17, bounds, 0);
  if (!rim) return false;
  const points = rim.points.map(({ value }) => value).sort((a, b) => a - b);
  const neutral = points[Math.floor(points.length / 2)];
  let dark = 0, bright = 0, count = 0;
  for (let y = rect.top; y < rect.bottom; y++) {
    for (let x = rect.left; x < rect.right; x++) {
      const intensity = frame.gray[y * frame.width + x];
      if (intensity <= neutral - 9) dark++;
      if (intensity >= neutral + 18) bright++;
      count++;
    }
  }
  return dark >= .09 * count && (bright < .19 * count || dark >= .72 * bright);
}

function hasLongAxisTurn(frame, rect, outline, comparisons) {
  const w = rect.right - rect.left, h = rect.bottom - rect.top;
  const major = Math.max(w, h);
  if (major < 32 || Math.min(w, h) > .42 * major || outline.length * 4 > .54 * major) return false;
  const axis = h > w ? 'vertical' : 'horizontal';
  const candidate = contour(frame.gray, frame.width, rect, { dx: 0, dy: 0 }, false, null, true, axis);
  if (!candidate || candidate.length < 6 || candidate.aspect > .30 ||
      candidate.length < 1.6 * outline.length || candidate.length * 3 < .40 * major ||
      candidate.area < 1.55 * outline.area) return false;
  const evidence = [];
  for (const { old, match: { shift, patch } } of comparisons) {
    const gap = old.time - frame.time;
    if (shift.error > 3.4 || Math.abs(gap) < .065 || Math.abs(gap) > .4) continue;
    const prior = contour(old.gray, frame.width, rect, shift, true, old.valid, true, axis);
    if (!prior || prior.aspect > .38 || prior.area < .53 * candidate.area || prior.area > 1.85 * candidate.area ||
        prior.length < .68 * candidate.length || prior.length > 1.55 * candidate.length) continue;
    const movement = Math.hypot(prior.x - candidate.x, prior.y - candidate.y);
    if (movement < 2.2 || movement > Math.max(9, 1.4 * candidate.length) ||
        !hasNarrowContrastTrack(frame, old, rect, shift, candidate, prior)) continue;
    const difference = 2 * (prior.angle - candidate.angle);
    const turn = Math.atan2(Math.sin(difference), Math.cos(difference)) / 2;
    evidence.push({ gap, turn, pixel: hasLocalChange(frame, old.gray, rect, patch, shift) });
  }
  return evidence.some(first => first.pixel && Math.abs(first.turn) >= .23 && evidence.some(second =>
    second.pixel && Math.abs(second.turn) >= .23 && first.turn * second.turn > 0 &&
    first.gap * second.gap > 0 && Math.abs(first.gap - second.gap) >= .064 &&
    Math.abs(first.turn - second.turn) <= .14 && evidence.some(other =>
      first.gap * other.gap < 0 && Math.abs(other.turn) <= .21)));
}

function recoverReviewLarvae(bitmap, boxes, sample, accepted, advanced = false) {
  const { frame } = sample;
  const aligned = sample.reviewAligned ?? sample.aligned;
  const { width, height } = frame;
  if (aligned.length < 2) return [];
  const candidates = suppressDuplicates(boxes.filter(box => box.secondaryAgreement &&
    !accepted.some(other => iou(box, other) >= .33)), .4, Infinity)
    .sort((a, b) => Number(atImageEdge(b, bitmap)) - Number(atImageEdge(a, bitmap)) || b.score - a.score);
  const shortlist = candidates.slice(0, 60);
  if (advanced && sample.extendShortlist && candidates.length > shortlist.length) {
    // Examina mais propostas corroboradas no quadro cheio, sem retirar as que já tinham prioridade.
    const remaining = candidates.slice(60).filter(box => box.score >= .19).sort((a, b) => b.score - a.score);
    shortlist.push(...remaining.slice(0, 36));
  }
  const confirmed = [];
  for (const [index, box] of shortlist.entries()) {
    const rect = reviewBounds(bitmap, frame, box);
    const nearEdge = Math.min(rect.left, rect.top, width - rect.right, height - rect.bottom) < 6;
    if (rect.right - rect.left < 4 || rect.bottom - rect.top < 4 || hasSpecularHighlight(frame, rect) ||
        (advanced && ((!box.nearMotionBody && Math.max(rect.right - rect.left, rect.bottom - rect.top) < 14) ||
          !hasDarkBodyContrast(frame, rect)))) continue;
    const comparisons = aligned.map(({ old, shift: scene }) => {
      let match = compareWithScene(frame, old, rect, scene);
      if (scene.verifyLocally && !(match?.shift.error <= 4.5)) {
        const texture = compareTexture(frame, old, rect, scene, 4);
        match = texture?.normalizedError <= 3.2 && texture.shift.error <= 7.2 ? texture : null;
      } else if (!match && advanced) {
        match = compareTexture(frame, old, rect, scene);
      }
      return { old, scene, match };
    }).filter(({ match }) => match);
    if (comparisons.length < 2) continue;
    const origin = { dx: 0, dy: 0 };
    const outline = contour(frame.gray, width, rect, origin, false, null, true) ??
      contour(frame.gray, width, rect, origin, false, null, false);
    if (!outline || outline.length < 1.45 || outline.aspect > .63) continue;
    const half = Math.max(4, Math.ceil(outline.length * 1.5));
    const core = {
      left: Math.floor(outline.x) - half, top: Math.floor(outline.y) - half,
      right: Math.ceil(outline.x) + half, bottom: Math.ceil(outline.y) + half,
    };
    const reflection = onReflectionEdge(frame, core);
    if (reflection && (!sample.recovered?.length || box.score < .25)) continue;

    const motion = [];
    for (const { old, scene, match: { shift, patch } } of comparisons) {
      const previous = contour(old.gray, width, rect, shift, true, old.valid, true) ??
        contour(old.gray, width, rect, shift, true, old.valid, false);
      if (!previous || previous.length < 1.25 || previous.aspect > .72) continue;
      const ratio = previous.area / outline.area;
      const gap = old.time - frame.time;
      const dx = previous.x - outline.x, dy = previous.y - outline.y;
      const move = Math.hypot(dx, dy);
      if (move < 1.4 || move > Math.max(12, outline.length * 3.2) || ratio < .33 || ratio > 3 ||
          Math.abs(gap) < .065) continue;
      motion.push({
        time: old.time, dx: dx / gap, dy: dy / gap, move, error: shift.error, recovered: scene.recovered,
        pixelChange: hasLocalChange(frame, old.gray, rect, patch, shift),
        strongContrast: advanced && shift.error <= 7.5 && hasNarrowContrastTrack(frame, old, rect, shift, outline, previous),
        smallBodyShapeChange: box.nearMotionBody && Math.abs(previous.aspect - outline.aspect) >= .24 &&
          Math.abs(Math.sin(previous.angle - outline.angle)) >= .32,
        flex: contourChanged(outline, previous),
      });
    }

    const clean = motion.filter(item => item.error <= 3.4);
    const additionalCandidate = index >= 60;
    if ((sample.requirePixelChange || additionalCandidate) && !motion.some(item => item.pixelChange)) continue;
    const repeatedMotion = hasConsistentTrajectory(clean);
    const smallTrack = box.score >= .33 && outline.length < 3.4 &&
      clean.filter(item => item.pixelChange).length >= 2 &&
      (repeatedMotion || clean.filter(item => item.flex && item.move >= 2).length >= 2);
    const elongatedTrack = box.score >= .36 && outline.aspect <= .32 && repeatedMotion;
    const edgeTrack = nearEdge && outline.length >= 3.4 && outline.aspect <= .3 && followsFrameEdge(motion);
    // Para corpos alongados, uma trajetória coerente também pode demonstrar independência do fundo.
    const stableTracks = motion.filter(item => item.error <= 5.4 && item.move >= Math.max(1.9, outline.length * .18) &&
      Math.abs(item.time - frame.time) <= .65);
    const longSwimmer = advanced && !sample.skipped && !reflection && box.score >= .255 &&
      outline.aspect <= .30 && outline.length >= 3.0 && hasConsistentTrajectory(stableTracks) &&
      stableTracks.filter(item => item.pixelChange).length >= 2 &&
      !hasStationaryOutline(frame, aligned, rect);
    const clearSwimmer = advanced && !sample.skipped && !reflection && box.score >= .30 &&
      outline.aspect <= .28 && outline.length >= 3.6 &&
      stableTracks.some((first, index) => stableTracks.slice(0, index).some(second =>
        first.flex && second.flex && (first.pixelChange || second.pixelChange) && Math.abs(first.time-second.time) >= .085)) &&
      !hasStationaryOutline(frame, aligned, rect);
    const strongFlex = motion.filter(item => item.error <= (item.recovered ? 5.2 : 3.8) && item.flex && item.move >= 2.2);
    const contrastTracks = motion.filter(item => item.strongContrast && item.move >= 1.6 && item.error <= 7.2);
    const independentShape = advanced && !sample.skipped && !reflection && box.score >= .235 &&
      outline.length >= 2.2 && outline.aspect <= .38 &&
      contrastTracks.some((first,i) => contrastTracks.slice(0,i).some(second =>
        Math.abs(first.time - second.time) >= .09 && (first.pixelChange || second.pixelChange) &&
        (first.flex || second.flex || (outline.length >= 3.5 && outline.aspect <= .28 && box.score >= .26 &&
          hasConsistentTrajectory([first, second]))))) &&
      !hasStationaryOutline(frame, aligned, rect);
    // Alvos muito pequenos precisam se deslocar pelo fundo entre observações confiáveis dos dois lados do quadro.
    const tinyTracks = box.nearMotionBody && advanced && !reflection && outline.aspect <= .38 &&
      Math.max(rect.right - rect.left, rect.bottom - rect.top) <= 15 ?
      motion.filter(item => item.error <= 2.6 && item.pixelChange && item.strongContrast) : [];
    const previous = tinyTracks.filter(item => item.time < frame.time && item.smallBodyShapeChange);
    const tinyBody = previous.length >= 2 && hasConsistentTrajectory(previous, .03) &&
      tinyTracks.some(item => item.time > frame.time && item.move >= 3 &&
        previous.every(old => old.dx * item.dx + old.dy * item.dy >=
          .75 * Math.hypot(old.dx, old.dy) * Math.hypot(item.dx, item.dy))) &&
      !hasStationaryOutline(frame, aligned, rect);
    const deformed = box.score >= .195 && outline.length >= 2.4 && strongFlex.some(item => item.pixelChange) &&
      strongFlex.some(first => strongFlex.some(second => Math.abs(first.time - second.time) >= .1));
    const flexAcrossFrames = sample.skipped && !reflection && box.score >= .275 && outline.length >= 3.3 &&
      outline.aspect <= .34 && hasRecoveredFlex(motion, strongFlex, frame.time);
    if (sample.skipped && !edgeTrack && !flexAcrossFrames && !(deformed && strongFlex.some(item => item.recovered))) continue;
    const established = deformed || tinyBody || (advanced && (independentShape || longSwimmer || clearSwimmer)) ||
      flexAcrossFrames || (!reflection && (edgeTrack || elongatedTrack || smallTrack));
    const recoveredAxis = !established && advanced && !sample.skipped && !reflection && box.score >= .28 &&
      hasLongAxisTurn(frame, rect, outline, comparisons);
    const secondOpinion = sample.secondLook && !reflection && !nearEdge &&
      (established || recoveredAxis) && !hasStationaryOutline(frame, aligned, rect);
    if ((sample.secondLook ? secondOpinion : established || recoveredAxis) &&
        (!advanced || (!touchesConnectedBoundary(frame, rect) && !followsRigidBackground(frame, rect, comparisons)))) {
      if (sample.secondLook) {
        const witnesses = motion.filter(item => item.error <= 3.8);
        const references = comparisons.filter(({ old }) => witnesses.some(item => item.time === old.time))
          .map(({ old, match }) => ({ old, shift: match.shift }));
        if (references.length >= 2) sample.secondLook.push({ box, rect, references });
      } else {
        confirmed.push({ ...box, movimento: true });
      }
    }
  }
  return confirmed;
}

function findIsolatedSwimmerHint(bitmap, boxes, sample, water) {
  if (!water.length || sample.references.length < 2 || sample.aligned.length < 2) return undefined;
  const { frame } = sample;
  for (const box of boxes.filter(box => box.score >= .285 && Math.max(box.width, box.height) >= 55 &&
    Math.max(box.width, box.height) <= 180 && Math.min(box.width, box.height) <= .64 * Math.max(box.width, box.height)).slice(0,6)) {
    if (Math.min(box.width,box.height) <= .46 * Math.max(box.width, box.height) && potentialSmallMotion(bitmap, box, sample)) return box;
    const rect = reviewBounds(bitmap, frame, box);
    if (onReflectionEdge(frame, rect) || hasSpecularHighlight(frame, rect)) continue;
    const outline = contour(frame.gray, frame.width, rect, { dx: 0, dy: 0 }, false, null, true) ??
      contour(frame.gray, frame.width, rect, { dx: 0, dy: 0 }, false);
    if (!outline || outline.length < 3 || outline.aspect > .34) continue;
    const narrowTransport = [];
    for (const { old, shift: scene } of sample.aligned) {
      const match = compareWithScene(frame, old, rect, scene) ?? compareTexture(frame, old, rect, scene);
      if (!match || match.shift.error > 6.6) continue;
      const prior = contour(old.gray, frame.width, rect, match.shift, true, old.valid, true) ??
        contour(old.gray, frame.width, rect, match.shift, true, old.valid);
      if (!prior || prior.aspect > .57 || prior.area / outline.area < .48 || prior.area / outline.area > 2.1) continue;
      const distance = Math.hypot(outline.x-prior.x, outline.y-prior.y);
      if (distance < .9 || distance > Math.max(12, outline.length * 3.2) ||
          !hasNarrowContrastTrack(frame, old, rect, match.shift, outline, prior)) continue;
      if (distance >= 2.4) return box;
      narrowTransport.push({ time:old.time, distance });
    }
    if (outline.aspect <= .22 && outline.length >= 5.5 &&
        narrowTransport.some((first,index) => narrowTransport.slice(0,index).some(second =>
          Math.abs(first.time - second.time) >= .10 && Math.max(first.distance,second.distance) >= 1.5))) return box;
  }
  return undefined;
}

function distinctMovingLarvae(boxes) {
  const distinct = [];
  for (const box of boxes.filter(box => box.label === 'larva' && box.movimento).sort((a, b) => b.score - a.score)) {
    const duplicate = distinct.some(other => iou(box, other) >= .35 ||
      intersection(box, other) >= .72 * Math.min(box.width * box.height, other.width * other.height));
    if (!duplicate) distinct.push(box);
  }
  return distinct;
}

function secondLookFrames(frame, references) {
  const nearest = references.filter(({ old }) => Math.abs(old.time - frame.time) <= 1.5).sort((a, b) =>
    Math.abs(a.old.time - frame.time) - Math.abs(b.old.time - frame.time));
  const frames = [{ old: frame, shift: { dx: 0, dy: 0, brightness: 0 } }];
  const previous = nearest.find(({ old }) => frame.time - old.time >= .02);
  const following = nearest.find(({ old }) => old.time - frame.time >= .02);
  if (previous) frames.push(previous);
  if (following) frames.push(following);
  for (const reference of nearest) {
    if (frames.length === 6) break;
    if (frames.every(({ old }) => Math.abs(old.time - reference.old.time) >= .02)) frames.push(reference);
  }
  return frames.sort((a, b) => a.old.time - b.old.time);
}

function drawSecondLookRegion(context, frame, rect, frames, id, topRow) {
  const size = Math.min(154, Math.max(44, Math.ceil(Math.max(rect.right - rect.left, rect.bottom - rect.top) * 2.3)));
  const left = Math.floor((rect.left + rect.right - size) / 2);
  const top = Math.floor((rect.top + rect.bottom - size) / 2);
  const crop = new OffscreenCanvas(size, size);
  const pixels = crop.getContext('2d');
  const image = pixels.createImageData(size, size);
  context.fillText(`Região ${id}`, 8, topRow + 16);
  for (const [index, { old, shift }] of frames.entries()) {
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const xx = Math.round(left + x + shift.dx), yy = Math.round(top + y + shift.dy);
        const valid = xx >= (old.valid?.left ?? 0) && xx < (old.valid?.right ?? frame.width) &&
          yy >= (old.valid?.top ?? 0) && yy < (old.valid?.bottom ?? frame.height);
        const value = valid ? old.gray[yy * frame.width + xx] - shift.brightness : 35;
        const index = (y * size + x) * 4;
        image.data[index] = image.data[index + 1] = image.data[index + 2] = value;
        image.data[index + 3] = 255;
      }
    }
    pixels.putImageData(image, 0, 0);
    const leftPanel = index % 3 * 160 + 4;
    const topPanel = topRow + Math.floor(index / 3) * 160 + 24;
    context.drawImage(crop, leftPanel, topPanel, 152, 152);
    context.fillText(`${Math.round((old.time - frame.time) * 1000)} ms`, leftPanel + 4, topPanel + 13);
    if (old === frame) {
      const scale = 152 / size;
      context.strokeStyle = '#80eaff';
      context.strokeRect(leftPanel + (rect.left - left) * scale, topPanel + (rect.top - top) * scale,
        (rect.right - rect.left) * scale, (rect.bottom - rect.top) * scale);
    }
  }
}

async function askSecondLook(review, frame, proposals) {
  if (review.secondLookAttempted || review.cancelled) return [];
  const selected = [];
  const sequences = [];
  for (const proposal of proposals.sort((a, b) =>
    Number(Boolean(a.advisory)) - Number(Boolean(b.advisory)) ||
    Number(Boolean(b.box.nearMotionBody)) - Number(Boolean(a.box.nearMotionBody)) || b.box.score - a.box.score)) {
    if (selected.some(other => iou(other.box, proposal.box) >= .35)) continue;
    const frames = secondLookFrames(frame, proposal.references);
    if (frames.length < 2) continue;
    selected.push(proposal);
    sequences.push(frames);
    if (selected.length >= 3) break;
  }
  if (!selected.length) {
    review.secondLookStatus = 'sem_quadros';
    return [];
  }
  review.secondLookAttempted = true;
  review.secondLookStatus = 'indisponivel';
  const controller = new AbortController();
  review.secondLookController = controller;
  const timeout = setTimeout(() => controller.abort(), 24000);
  try {
    const heights = sequences.map(frames => 24 + Math.ceil(frames.length / 3) * 160);
    const sheet = new OffscreenCanvas(480, heights.reduce((total, height) => total + height, 0));
    const context = sheet.getContext('2d');
    context.fillStyle = '#20242a';
    context.fillRect(0, 0, sheet.width, sheet.height);
    context.fillStyle = '#ffffff';
    context.font = '13px sans-serif';
    let top = 0;
    selected.forEach(({ rect }, index) => {
      drawSecondLookRegion(context, frame, rect, sequences[index], index + 1, top);
      top += heights[index];
    });
    const blob = await sheet.convertToBlob({ type: 'image/jpeg', quality: .9 });
    const bytes = new Uint8Array(await blob.arrayBuffer());
    if (controller.signal.aborted || !bytes.length || bytes.length > 512 * 1024) return [];
    let binary = '';
    for (const byte of bytes) binary += String.fromCharCode(byte);
    self.postMessage({ type: 'review-second-look', id: review.id });
    const response = await fetch(secondLook.url, {
      method: 'POST', credentials: 'same-origin', signal: controller.signal,
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': secondLook.csrf },
      body: JSON.stringify({ modo: 'video_segunda_leitura', formato: 'sequencia', regioes: selected.map((_, i) => i + 1),
        quadros: [{ tempo_ms: Math.round(frame.time * 1000), jpeg: btoa(binary) }] }),
    });
    if (!response.ok || review.cancelled) return [];
    const result = await response.json();
    if (review.cancelled || !Array.isArray(result?.regioes)) return [];
    review.secondLookStatus = 'concluida';
    if (Array.isArray(result.avaliacoes)) review.secondLookAssessments = result.avaliacoes;
    return selected.filter((_, index) => result.regioes.includes(index + 1));
  } catch {
    // A decisão local já foi calculada e pode ser exibida mesmo sem resposta.
    return [];
  } finally {
    clearTimeout(timeout);
    review.secondLookController = undefined;
  }
}

function regionsForOpenAI(frame, bitmap, boxes, water, aligned) {
  const regions = suppressDuplicates(boxes, .35, 3);
  if (!regions.length) {
    const area = water[0] ?? { x: 0, y: 0, width: bitmap.width, height: bitmap.height };
    const side = Math.min(144, area.width, area.height);
    regions.push({ x: area.x + (area.width - side) / 2, y: area.y + (area.height - side) / 2,
      width: side, height: side, score: 0 });
  }
  return regions.map(box => {
    const rect = reviewBounds(bitmap, frame, box);
    const references = aligned.flatMap(({ old, shift }) => {
      const fit = compareWithScene(frame, old, rect, shift);
      return fit ? [{ old, shift: fit.shift }] : [];
    });
    return { box, rect, references, advisory: true };
  });
}

async function inspectPausedFrame(review, frame) {
  const { id } = review;
  const { bitmap, data, full, water, areas, larvae, sample, zooms, dirty, supplemental } = frame;
  const focused = larvae.slice(0, 8).flatMap(box => {
    const point = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    const side = Math.max(224, Math.min(416, Math.round(Math.max(box.width, box.height) * 4)));
    return [tileAround(full, bitmap, point, side), tileAround(full, bitmap, point, side * 2)];
  });
  const regions = [...zooms, ...gridTiles(full), ...gridTiles(full, 512, 6), ...focused, ...(sample?.detail ?? []),
    ...(dirty ? gridTiles(dirty, 384) : [])];
  const tiles = regions.filter((tile, index) => regions.findIndex(other => iou(tile, other) >= .85) === index);
  const hints = [...(frame.reviewHints ?? [])];
  const assist = secondLook && !review.secondLookAttempted && data.videoGravado &&
    (data.revisaoAutomatica || data.revisaoPausada);
  if (hints.length && sample.aligned.length === 1) {
    for (const { point, span } of sample.movementCandidates?.slice(3) ?? []) {
      if (review.cancelled) return;
      const anchor = tileAround(sample.frame, bitmap, point, Math.min(104, Math.max(38, Math.round(span * 2.2))));
      if (hints.some(box => containsCenter(anchor, box))) continue;
      const close = tileAround(sample.frame, bitmap, point, 448);
      const wide = tileAround(sample.frame, bitmap, point, 640);
      const agrees = box => containsCenter(anchor, box) && hasLarvaSurface(bitmap, box, water, true);
      const focused = (await detect(bitmap, close, stages.larvas, .28, 'contrast')).filter(agrees);
      if (!focused.length) continue;
      const broad = (await detect(bitmap, wide, stages.larvas, .21, 'contrast')).filter(agrees);
      for (const a of focused) {
        const b = broad.find(box => iou(a, box) >= .4);
        if (b) hints.push({ ...a, region: close }, { ...b, region: wide });
      }
    }
  }
  const scope = frame.assistedOnly ? frame.assistedHints : hints;
  const matchesHint = box => scope.some(hint => iou(hint, box) >= .38);
  const proposals = [...hints];
  const confirmMotion = Boolean(sample);
  const primaryScore = confirmMotion ? Math.min(stages.larvas.minScore, .24) : stages.larvas.minScore;
  const score = confirmMotion ? Math.min(primaryScore, .135) : primaryScore;
  for (const [index, tile] of tiles.entries()) {
    if (review.cancelled) return;
    const boxes = confirmMotion && tile.anchor ? await detectZoom(bitmap, tile, Math.min(primaryScore, .22)) :
      await detect(bitmap, tile, stages.larvas, score);
    // O WASM pode concluir em uma microtarefa. Cede a fila ao comando de cancelar.
    if ((index + 1) % 4 === 0) await new Promise(resolve => setTimeout(resolve, 0));
    if (review.cancelled) return;
    proposals.push(...boxes.map(box => ({ ...box, region: tile })));
    if ((index + 1) % 8 === 0 || index + 1 === tiles.length) {
      self.postMessage({ type: 'review-progress', id, coverage: index + 1, totalTiles: tiles.length });
    }
  }
  if (confirmMotion && (sample.reviewAligned ?? sample.aligned).filter(({ shift }) => shift.error <= 3.5).length >= 2) {
    for (const { anchor } of zooms.filter(tile => tile.anchor)) {
      const agreesWithMotion = box => containsCenter(anchor, box) &&
        intersection(anchor, box) >= Math.min(box.width * box.height, anchor.width * anchor.height) * .5;
      if (proposals.some(box => box.motionVerified && agreesWithMotion(box))) continue;
      const point = { x: anchor.x + anchor.width / 2, y: anchor.y + anchor.height / 2 };
      const side = Math.max(288, Math.min(480, Math.round(Math.max(anchor.width, anchor.height) * 6 / 32) * 32));
      const near = tileAround(full, bitmap, point, side);
      const far = tileAround(full, bitmap, point, side + 192);
      const close = (await detect(bitmap, near, stages.larvas, .17)).filter(agreesWithMotion);
      if (review.cancelled) return;
      if (!close.length) continue;
      const wide = (await detect(bitmap, far, stages.larvas, .145)).filter(agreesWithMotion);
      if (review.cancelled) return;
      for (const box of close.filter(box => box.score >= .19 && wide.some(other => iou(box, other) >= .35))) {
        proposals.push({ ...box, motionVerified: true, region: near });
      }
    }
  }
  const visible = proposals.filter(box => (box.motionVerified || box.score >= primaryScore) &&
    hasLarvaSurface(bitmap, box, water, confirmMotion))
    .map(({ region, ...box }) => ({ ...box, reviewAgreement: confirmMotion && box.score >= .265 &&
      proposals.some(other => other.region !== region && other.score >= .24 && iou(box, other) >= .4) }));
  const candidates = [
    ...suppressDuplicates(visible.filter(box => !box.motionVerified), .4, Infinity),
    ...suppressDuplicates(visible.filter(box => box.motionVerified), .4, Infinity),
  ];
  const refined = confirmMotion && !supplemental ? inspectLarvae(bitmap, candidates, data, true, sample, true) : null;
  const previouslyConfirmed = [...larvae, ...(refined?.boxes ?? [])];
  let boxes = candidates;
  let reviewAligned;
  const verifiedRegions = [];
  if (confirmMotion) {
    const shortlist = suppressDuplicates(proposals.filter(box => box.score >= .19 &&
      Math.max(box.width, box.height) <= 82), .35, Infinity);
    const closeups = shortlist.filter(box => potentialSmallMotion(bitmap, box, sample)).slice(0, 16);
    let sharpened = 0;
    for (const box of closeups) {
      if (review.cancelled) return;
      const point = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
      const side = Math.max(256, Math.min(420, Math.round(Math.max(box.width, box.height) * 5)));
      const tile = tileAround(full, bitmap, point, side);
      const found = await detect(bitmap, tile, stages.larvas, .13);
      const matches = found.filter(other => iou(box, other) >= .26);
      if (!review.cancelled && sharpened < 4 && !matches.some(other => other.score >= .145)) {
        sharpened++;
        const enhanced = await detect(bitmap, tile, stages.larvas, .145, true);
        matches.push(...enhanced.filter(other => iou(box, other) >= .34));
      }
      proposals.push(...matches.map(other => ({ ...other, region: tile })));
      await new Promise(resolve => setTimeout(resolve, 0));
    }
    if (review.cancelled) return;

    // Uma caixa fraca só entra no pente-fino com apoio de outro tamanho de recorte.
    const corroborated = proposals.filter(box => hasLarvaSurface(bitmap, box, water, true) ||
      (sample.recovered?.length && water.length && atImageEdge(box, bitmap)))
      .map(({ region, ...box }) => {
        const support = proposals.filter(other => other.region !== region && other.score >= .13 &&
          iou(box, other) >= .34 && Math.abs(other.region.width - region.width) >= 65);
        return { ...box, secondaryAgreement: support.length > 0 &&
          (box.score >= .19 || support.length >= 2 || support[0].score >= .145) };
      });
    const extra = recoverReviewLarvae(bitmap, corroborated, sample, previouslyConfirmed);
    boxes = distinctMovingLarvae([...previouslyConfirmed, ...extra])
      .filter(box => !hasBrightColoredFragment(bitmap, box, sample.frame));
    const comparable = sample.reviewAligned ?? sample.aligned ?? [];
    const needsStabilization = frame.reason !== 'movimento' || !boxes.length || comparable.length < 2;
    let recoveryCandidates = needsStabilization ? corroborated : [];
    if (!needsStabilization && frame.isolatedHint) {
      const hint = frame.isolatedHint;
      const center = { x: hint.x + hint.width / 2, y: hint.y + hint.height / 2 };
      const region = tileAround(full, bitmap, center, Math.max(hint.width, hint.height) * 8);
      // Nesta pausa, só a vizinhança do movimento observado precisa da confirmação adicional.
      recoveryCandidates = corroborated.filter(box => containsCenter(region, box));
    }
    if (scope.length) recoveryCandidates = corroborated.filter(matchesHint);
    if (!sample.skipped && sample.recoveryReferences?.length >= 2 &&
        recoveryCandidates.some(box => box.secondaryAgreement && !boxes.some(other => iou(box, other) >= .33))) {
      reviewAligned = stabilizeReviewReferences(sample, sample.recoveryReferences, frame.partialWaterTrigger);
      const recovered = recoverReviewLarvae(bitmap, recoveryCandidates, {
        ...sample, reviewAligned,
        extendShortlist: frame.reason === 'movimento' && !frame.partialWaterTrigger,
        requirePixelChange: frame.partialWaterTrigger,
      }, boxes, true);
      for (const box of distinctMovingLarvae(recovered)) {
        if (!hasBrightColoredFragment(bitmap, box, sample.frame) && !boxes.some(other => iou(box, other) >= .32 ||
          intersection(box, other) >= .70 * Math.min(box.width * box.height, other.width * other.height))) boxes.push(box);
      }
    }
    if (assist && !sample.skipped && !review.cancelled) {
      const supplementalHints = frame.assistedHints ?? [];
      const candidatesForSecondLook = [
        ...supplementalHints.map(({ region, ...box }) => ({ ...box, secondaryAgreement: true })),
        ...corroborated.filter(box => box.secondaryAgreement && box.score >= .18 && (!scope.length || matchesHint(box))),
      ];
      const references = sample.recoveryReferences ?? sample.references;
      if (candidatesForSecondLook.length && references?.length >= 2) {
        reviewAligned ??= stabilizeReviewReferences(sample, references, frame.partialWaterTrigger);
        recoverReviewLarvae(bitmap, candidatesForSecondLook, {
          ...sample, reviewAligned, secondLook: verifiedRegions,
        }, boxes, true);
      }
    }
  }
  const openAiFrame = sample?.frame ?? frame.referenceFrame;
  if (assist && openAiFrame && !review.cancelled) {
    const anchors = zooms.filter(tile => tile.anchor).map(({ anchor }) => ({ ...anchor, score: 0 }));
    const motionRegions = [...boxes, ...hints, ...(frame.assistedHints ?? []), frame.isolatedHint, ...anchors].filter(Boolean);
    const existing = regionsForOpenAI(openAiFrame, bitmap, motionRegions, water,
      reviewAligned ?? sample?.reviewAligned ?? sample?.aligned ?? []);
    const approved = await askSecondLook(review, openAiFrame, [
      ...verifiedRegions.filter(({ box }) => !hasBrightColoredFragment(bitmap, box, openAiFrame)), ...existing,
    ]);
    // A seleção só muda quais recortes voltam ao verificador local original.
    const prioritized = approved.filter(box => !box.advisory).map(({ box: { motionVerified, ...box } }) => box);
    if (prioritized.length && !review.cancelled) {
      const checked = inspectLarvae(bitmap, prioritized, data, true, sample, true);
      for (const box of checked.boxes) {
        if (!boxes.some(other => iou(box, other) >= .32 ||
            intersection(box, other) >= .70 * Math.min(box.width * box.height, other.width * other.height))) {
          boxes.push(box);
        }
      }
    }
  }
  // Quando só os recortes motivaram a pausa, exibe a confirmação daquele movimento.
  if (scope.length) boxes = boxes.filter(matchesHint);
  return {
    type: 'review-result', id, boxes: [...areas, ...boxes.map(({ reviewAgreement, secondaryAgreement, nearMotionBody, ...box }) => box)],
    width: full.width, height: full.height,
    ...(confirmMotion ? { movimento: { candidates: refined?.candidates ?? candidates.length,
      compared: refined?.compared ?? 0, hasReference: (sample.reviewAligned ?? sample.aligned).length >= 2 } } : {}),
    tiles: tiles.length, coverage: tiles.length, totalTiles: tiles.length, count: boxes.length,
    groupReviewed: confirmMotion && boxes.length >= crowdedLarvaCount,
    ...(review.secondLookStatus ? { segundaLeitura: review.secondLookStatus } : {}),
    ...(review.secondLookAssessments ? { avaliacoesOpenAI: review.secondLookAssessments } : {}),
  };
}

async function runPausedReview(id, inspect) {
  const review = { id, cancelled: false };
  activeReview = review;
  try {
    const result = await inspect(review);
    if (result && !review.cancelled) self.postMessage(result);
  } catch (error) {
    if (!review.cancelled) {
      console.error('Falha no pente-fino do quadro pausado.', error);
      self.postMessage({ type: 'review-result', id, unavailable: true });
    }
  } finally {
    if (activeReview === review) activeReview = undefined;
    if (review.cancelled) self.postMessage({ type: 'review-result', id, cancelled: true });
  }
}

function waitForDistantReviewFrames(review) {
  return new Promise(resolve => {
    const timeout = setTimeout(() => review.receiveFrames?.([]), 7000);
    review.receiveFrames = frames => {
      clearTimeout(timeout);
      review.receiveFrames = undefined;
      resolve(frames);
    };
    self.postMessage({ type: 'review-expand', id: review.id });
  });
}

function reviewedFrame(time, result) {
  const { boxes, width, height, count, movimento, groupReviewed, tiles, coverage, totalTiles, segundaLeitura, avaliacoesOpenAI } = result;
  return { time, boxes, width, height, count, movimento, groupReviewed, tiles, coverage, totalTiles,
    ...(segundaLeitura ? { segundaLeitura } : {}), ...(avaliacoesOpenAI ? { avaliacoesOpenAI } : {}) };
}

function closeReviewBitmaps(neighbors) {
  for (const bitmap of new Set(neighbors.map(item => item.bitmap))) bitmap.close();
}

async function inspectPlaybackGap(data) {
  let dimensions;
  for (const { time, bitmap, referenceFor } of data.frames.filter(frame => frame.inspect)) {
    const full = { x: 0, y: 0, width: bitmap.width, height: bitmap.height };
    dimensions = { width: full.width, height: full.height };
    if (!stages.larvas.session) break;
    const references = data.frames.filter(frame => !frame.inspect && frame.referenceFor === referenceFor);
    const sample = larvaMotion.prepareSkipped(bitmap, time, data.geracao, references);
    const usable = sample.aligned.filter(({ shift }) => shift.error <= 6.4);
    const previous = usable.filter(({ old }) => time - old.time >= .115);
    const aligned = previous.length >= 2 ? previous : usable;
    if (aligned.length < 2) continue;
    const { areas } = await findAreas(bitmap, full, false);
    const water = areas.filter(box => box.label === 'agua_visivel');
    if (!water.some(area => area.score >= .35 && area.width * area.height >= full.width * full.height * .045)) continue;
    const reviewHints = await proposeSubtleWaterMotion(sample.frame, aligned, bitmap, water);
    if (!reviewHints.length) continue;
    const candidates = reviewHints.map(({ region, ...box }) => ({ ...box, secondaryAgreement: true }));
    const reviewAligned = stabilizeReviewReferences(sample, sample.references);
    const larvae = recoverReviewLarvae(bitmap, candidates, { ...sample, reviewAligned, requirePixelChange: true }, [], true)
      .filter(box => !hasBrightColoredFragment(bitmap, box, sample.frame));
    if (!larvae.length) continue;
    sample.reviewAligned = reviewAligned;
    sample.recoveryReferences = sample.references;
    const request = { id: data.id, tempoVideo: time, geracao: data.geracao, videoGravado: true, revisaoAutomatica: true };
    reviewFrame = { bitmap, full, areas, water, sample, data: request,
      larvae, zooms: [], reason: 'movimento', reviewHints, supplemental: true };
    return { ...dimensions, boxes: areas, recapturedTime: time, reviewReason: 'movimento',
      recapturedReferences: sample.references.map(reference => reference.time) };
  }
  return { ...dimensions, boxes: [] };
}

async function inspectAlternateFrames(review, frame, neighbors, reviewed, expanded) {
  const center = frame.data.tempoVideo;
  const candidates = neighbors.filter(item => item.inspect && (!expanded ||
    (item.time >= center - 5 && item.time <= center + 5))).slice(0, 5).map(({ time, bitmap, referenceFor }) => {
    const references = neighbors.filter(item => !item.inspect && item.referenceFor === referenceFor);
    const sample = larvaMotion.prepareSkipped(bitmap, time, frame.data.geracao, references);
    const shift = Math.max(0, ...sample.recovered.map(({ shift }) => Math.max(Math.abs(shift.dx), Math.abs(shift.dy))));
    const aligned = sample.reviewAligned.filter(item => item.shift.error <= 4.8).length;
    return { time, bitmap, sample, shift, aligned };
  }).filter(item => item.aligned >= 2 && (expanded || item.shift > sceneSearchRadius))
    .sort((a, b) => b.aligned - a.aligned || b.shift - a.shift);
  let checked = 0;
  for (const { time, bitmap, sample } of candidates) {
    if (review.cancelled) return;
    const { areas } = await findAreas(bitmap, frame.full, false);
    const water = areas.filter(box => box.label === 'agua_visivel');
    if (!water.some(area => area.score >= .35 && area.width * area.height >= frame.full.width * frame.full.height * .045) ||
        review.cancelled) continue;
    checked++;
    const result = await inspectPausedFrame(review, {
      ...frame, bitmap, sample: { ...sample, skipped: !expanded }, data: { ...frame.data, tempoVideo: time }, water, areas,
      zooms: [], larvae: [], dirty: undefined, assistedHints: [], assistedOnly: false, supplemental: true,
    });
    if (!result || review.cancelled) return;
    reviewed.push(reviewedFrame(time, result));
    if (result.count) return { ...result, reviewTime: time };
    if (checked >= (expanded ? 1 : 2)) return;
  }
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
  if (data.type === 'cancel-review') {
    if (activeReview?.id === data.id) {
      activeReview.cancelled = true;
      activeReview.secondLookController?.abort();
      activeReview.receiveFrames?.([]);
    }
    return;
  }
  if (data.type === 'review-neighbors') {
    const neighbors = data.neighbors ?? [];
    if (activeReview?.id === data.id && activeReview.receiveFrames) activeReview.receiveFrames(neighbors);
    else closeReviewBitmaps(neighbors);
    return;
  }
  if (data.type === 'review') {
    let neighbors = data.neighbors ?? [];
    if (reviewFrame?.data.id !== data.id) {
      closeReviewBitmaps(neighbors);
      self.postMessage({ type: 'review-result', id: data.id, unavailable: true });
      return;
    }
    const frame = reviewFrame;
    reviewFrame = undefined;
    try {
      await runPausedReview(data.id, async review => {
        if (neighbors.length) larvaMotion.extend(frame.sample, neighbors.filter(item => item.referenceFor === undefined));
        const main = await inspectPausedFrame(review, frame);
        if (!main || review.cancelled) return;
        const reviewedFrames = [reviewedFrame(frame.data.tempoVideo, main)];
        if (frame.reviewHints?.length || frame.assistedOnly) return { ...main, reviewedFrames };
        let visible = await inspectAlternateFrames(review, frame, neighbors, reviewedFrames, false) ?? main;
        const uncertain = frame.reason === 'movimento' || !main.movimento?.hasReference ||
          (main.movimento.candidates > 0 && !main.movimento.compared);
        if (data.expand && !review.cancelled && !visible.count && uncertain) {
          closeReviewBitmaps(neighbors);
          neighbors = [];
          const extra = await waitForDistantReviewFrames(review);
          try {
            if (!review.cancelled) visible = await inspectAlternateFrames(review, frame, extra, reviewedFrames, true) ?? visible;
          } finally {
            closeReviewBitmaps(extra);
          }
        }
        return { ...visible, reviewedFrames };
      });
    } finally {
      closeReviewBitmaps(neighbors);
      frame.bitmap.close();
    }
    return;
  }
  reviewFrame?.bitmap.close();
  reviewFrame = undefined;
  if (data.type === 'gap') {
    try {
      const result = await inspectPlaybackGap(data);
      self.postMessage({ type: 'result', id: data.id, ...result });
    } catch (error) {
      console.warn('Não foi possível analisar a lacuna da reprodução.', error);
      self.postMessage({ type: 'result', id: data.id, boxes: [] });
    } finally {
      closeReviewBitmaps(data.frames.filter(({ bitmap }) => bitmap !== reviewFrame?.bitmap));
    }
    return;
  }
  if (data.type === 'load') {
    try {
      secondLook = undefined;
      if (typeof data.segundaLeitura?.url === 'string') {
        const origin = new URL(self.location?.href ?? import.meta.url);
        const url = new URL(data.segundaLeitura.url, origin);
        if (url.origin === origin.origin && (url.protocol === 'http:' || url.protocol === 'https:')) {
          secondLook = { url: url.href, csrf: data.segundaLeitura.csrf || '' };
        }
      }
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
    const searchLarvae = data.buscarLarvas && Boolean(stages.larvas.session);
    if (data.revisaoPausada) {
      if (!searchLarvae) {
        self.postMessage({ type: 'review-result', id, unavailable: true });
        return;
      }
      await runPausedReview(id, async review => {
        const sample = larvaMotion.prepare(
          bitmap, data.tempoVideo, data.geracao, data.referencia, data.referenciaAnterior, data.referenciaIntermediaria,
        );
        if (sample.references.length >= 2) {
          sample.aligned = alignScene(sample.frame, sample.references);
          compensateZoom(sample);
        }
        const { areas } = await findAreas(bitmap, full, true);
        const water = areas.filter(box => box.label === 'agua_visivel');
        return inspectPausedFrame(review, { bitmap, data, full, water, areas, larvae: [], zooms: [],
          sample: sample.references.length >= 2 ? sample : undefined, referenceFrame: sample.frame });
      });
      return;
    }
    const scan = searchLarvae ? getSweep(full, data.geracao) : null;
    if (!searchLarvae || data.detalhe) sweep = undefined;
    const checkMotion = !data.detalhe && Number.isFinite(data.tempoVideo);
    const recorded = scan && checkMotion && data.videoGravado;
    const revisit = recorded ? scan.revisit : null;
    const dimensions = { width: bitmap.width, height: bitmap.height };
    let sample, waterResult;
    let zooms = [];
    if (recorded) {
      scan.revisit = null;
      sample = larvaMotion.prepare(
        bitmap, data.tempoVideo, data.geracao, data.referencia, data.referenciaAnterior, data.referenciaIntermediaria,
      );
      sample.aligned = alignScene(sample.frame, sample.references);
      sample.recovered = data.revisaoAutomatica?.larvas && sample.aligned.length < 2 ?
        alignScene(sample.frame, sample.references, true).filter(({ shift }) => shift.recovered) : [];
      compensateZoom(sample);
      const ranked = movingTiles(sample.frame, sample.aligned, bitmap, sample);
      const other = ranked.length < 2 ? revisit ?? motionTile(sample.frame, sample.aligned, bitmap) : null;
      zooms = (ranked.length === 2 ? ranked : [...ranked, other].filter(Boolean))
        .filter((tile, index, list) => list.findIndex(other => iou(tile, other) >= .65) === index);
      waterResult = recentAreas(scan, sample, bitmap);
    }
    const zoomScore = Math.min(stages.larvas.minScore, .22);
    const zoomBoxes = new Map();
    let showedEarly = false;
    let detailBoxes = [];
    let earlyLarvae = [];
    if (zooms.length && scan.framesWithoutGlobal < 2) {
      // Entrega a caixa do recorte antes das inferências de água para manter a marcação no instante correto.
      for (const zoom of zooms) {
        if (zoomBoxes.size && performance.now() - started >= recordedBudget) break;
        zoomBoxes.set(zoom, await detectZoom(bitmap, zoom, zoomScore));
      }
      const areasForMotion = waterResult?.areas ?? [];
      const waterForMotion = areasForMotion.filter(box => box.label === 'agua_visivel');
      if (sample?.detail?.length >= 2 && performance.now() - started < recordedBudget) {
        // Reexamina alvos de movimento compacto na mesma imagem antes de confirmar nos quadros vizinhos.
        const panel = await detectPanel(bitmap, sample.detail, .20);
        const candidates = panel.filter(box => box.score >= .24 && hasLarvaSurface(bitmap, box, waterForMotion, true));
        detailBoxes = inspectLarvae(bitmap, candidates, data, true, sample).boxes;
      }
      const proposed = [...zoomBoxes.values()].flat();
      if (proposed.length || detailBoxes.length) {
        const areas = waterResult?.areas ?? [];
        const water = areas.filter(box => box.label === 'agua_visivel');
        const candidates = suppressDuplicates(proposed.filter(box => hasLarvaSurface(bitmap, box, water, true)), .4, 24);
        const { boxes: primary, ...motion } = inspectLarvae(bitmap, candidates, data, true, sample);
        const boxes = suppressDuplicates([...primary, ...detailBoxes]
          .filter(box => !hasBrightColoredFragment(bitmap, box, sample.frame)), .4, 24);
        if (boxes.length) {
          showedEarly = true;
          earlyLarvae = boxes;
          self.postMessage({
            type: 'larvae', id, boxes: [...areas, ...boxes], ...dimensions,
            tiles: zoomBoxes.size, coverage: scan.visited, totalTiles: scan.grid.length, movimento: motion,
          });
        }
      }
    }
    if (!waterResult) {
      waterResult = await findAreas(bitmap, full, data.detalhe);
      if (recorded) scan.water = { ...waterResult, frame: sample.frame };
    }
    const { areas, closeup } = waterResult;
    if (searchLarvae && !data.detalhe && !showedEarly) {
      self.postMessage({ type: 'areas', id, boxes: areas, ...dimensions });
    }
    let tiles = 0;
    let coverage = scan?.visited ?? 0;
    const report = (type, visibleLarvae = [], motion, reviewReason, skippedTime) => self.postMessage({
      type, id, boxes: [...areas, ...visibleLarvae],
      tiles, coverage, totalTiles: scan?.grid.length ?? 0, ...dimensions,
      ...(motion ? { movimento: motion } : {}),
      ...(reviewReason ? { reviewReason } : {}),
      ...(Number.isFinite(skippedTime) ? { skippedTime } : {}),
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
    const priorities = [...zooms];
    if (target && zooms.every(zoom => iou(zoom, target) < .85)) priorities.push(target);
    const focusedTiles = [...priorities, ...hints.slice(scan.focus), ...hints.slice(0, scan.focus)];
    const larvae = [];
    const inspected = [];
    let globalTiles = 0;
    let focused = 0;
    const limit = data.detalhe ? scan.grid.length + focusedTiles.length : maxLiveTiles;
    while (tiles < limit && (globalTiles < scan.grid.length || focused < focusedTiles.length)) {
      // Alterna a primeira inferência para preservar a aproximação mesmo em aparelhos lentos.
      const focusFirst = !tiles && !data.detalhe && scan.framesWithoutGlobal < 2 &&
        (priorities.length || scan.preferFocus);
      const useFocus = focused < focusedTiles.length &&
        (focusFirst || globalTiles > focused || globalTiles === scan.grid.length);
      const tile = useFocus ? focusedTiles[focused] :
        scan.grid[(scan.cursor + globalTiles) % scan.grid.length];
      const cached = zoomBoxes.get(tile);
      if (!cached && tiles && !data.detalhe &&
          performance.now() - started >= (recorded ? recordedBudget : liveBudget)) break;
      const isZoom = zooms.includes(tile);
      const boxes = cached ?? (isZoom ? await detectZoom(bitmap, tile, zoomScore) : await detect(bitmap, tile, stages.larvas));
      if (isZoom && !revisit && boxes.length) {
        // A confirmação de movimento vale somente para o quadro que gerou o recorte.
        const { anchor, ...region } = tile;
        scan.revisit = region;
      }
      larvae.push(...boxes);
      inspected.push(tile);
      tiles++;
      if (useFocus) focused++;
      else globalTiles++;
    }
    if (!data.detalhe) {
      scan.cursor = (scan.cursor + globalTiles) % scan.grid.length;
      scan.visited = Math.min(scan.grid.length, scan.visited + globalTiles);
      if (hints.length) {
        const hintsUsed = Math.max(0, focused - priorities.length);
        scan.focus = (scan.focus + hintsUsed) % hints.length;
      }
      scan.preferFocus = !scan.preferFocus;
      scan.framesWithoutGlobal = globalTiles ? 0 : scan.framesWithoutGlobal + 1;
    }
    coverage = data.detalhe ? globalTiles : scan.visited;
    const visibleLarvae = suppressDuplicates(larvae.filter(box =>
      hasLarvaSurface(bitmap, box, water, checkMotion)), .4, 24);
    if (checkMotion) {
      try {
        const { boxes, ...motion } = inspectLarvae(bitmap, visibleLarvae, data, recorded, sample);
        const confirmed = suppressDuplicates([...boxes, ...detailBoxes]
          .filter(box => !recorded || !hasBrightColoredFragment(bitmap, box, sample.frame)), .4, 24);
        scan.target = confirmed.length ? inspected.find(tile => containsCenter(tile, confirmed[0])) : null;
        if (recorded && data.revisaoAutomatica) {
          const larvae = distinctMovingLarvae([...confirmed, ...earlyLarvae]);
          const dirty = !larvae.length && data.revisaoAutomatica.agua && sample.references.length >= 2 ?
            water.find(box => hasDenseDebris(bitmap, box)) : undefined;
          const group = larvae.length >= crowdedLarvaCount && data.revisaoAutomatica.grupo;
          const stableAnchor = sample.aligned.length >= 2 && zooms.some(tile => tile.anchor);
          const motionInWater = sample.aligned.length > 0 && sample.detail?.length >= 3 && water.some(area =>
            area.score >= .50 && sample.detail.filter(tile => containsCenter(area, tile)).length >= 2);
          const persistentProposal = sample.aligned.length > 0 && water.length > 0 && motion.compared >= 2 &&
            visibleLarvae.some(box => box.score >= .33);
          const nearWater = motion.compared > 0 && sample.aligned.filter(({ shift }) => shift.error <= 5).length >= 2 &&
            water.some(area => area.score >= .35 && area.width * area.height >= bitmap.width * bitmap.height * .045 &&
              visibleLarvae.some(box => box.score >= .30 && containsCenter(padRegion(area, bitmap), box)));
          const largeCameraShift = sample.recovered.some(({ shift }) =>
            Math.max(Math.abs(shift.dx), Math.abs(shift.dy)) > sceneSearchRadius);
          const stabilizedWater = largeCameraShift && water.some(area => area.score >= .35) &&
            (zooms.length > 0 || visibleLarvae.length > 0);
          const activeSurface = sample.detail?.length >= 2 && sample.aligned.filter(({ shift }) => shift.error <= 3.5).length >= 2 &&
            water.some(area => area.score >= .38 && area.width * area.height >= .10 * full.width * full.height) &&
            visibleLarvae.some(box => box.score >= .23);
          const broadWater = water.some(area => area.score >= .35 && area.width * area.height >= .045 * full.width * full.height);
          if (broadWater) scan.lastWetFrame = data.tempoVideo;
          const missedMotion = Number.isFinite(data.revisaoAutomatica.quadroPulado) &&
            data.tempoVideo - scan.lastWetFrame <= .8 && sample.references.length >= 2;
          const compactCandidates = visibleLarvae.filter(box =>
            box.score >= .285 && Math.max(box.width, box.height) <= 110);
          const clusteredCandidates = sample.references.length >= 2 && (broadWater || sample.aligned.length > 0) &&
            compactCandidates.length >= 3;
          const clusterInPartialWater = sample.references.length >= 2 && !sample.aligned.length &&
            motion.compared >= 2 && compactCandidates.length >= 3 && water.some(area =>
              area.score >= .27 && area.width * area.height >= .025 * full.width * full.height);
          const isolatedSwimmer = broadWater && !larvae.length && data.revisaoAutomatica.larvas &&
            findIsolatedSwimmerHint(bitmap, visibleLarvae, sample, water);
          const motionHint = stableAnchor || motionInWater || persistentProposal || nearWater ||
            stabilizedWater || activeSurface || missedMotion || clusteredCandidates;
          const partialWaterTrigger = clusterInPartialWater && !motionHint && !isolatedSwimmer;
          const localized = !larvae.length && data.revisaoAutomatica.larvas &&
            (motionHint || isolatedSwimmer || partialWaterTrigger);
          let reason = group ? 'grupo' : larvae.length && data.revisaoAutomatica.larvas ? 'larva' :
            dirty ? 'agua' : localized ? 'movimento' : undefined;
          const subtleProposals = !reason && !larvae.length && visibleLarvae.length === 0 && broadWater &&
            data.revisaoAutomatica.larvas && sample.aligned.length >= 2 ?
            await proposeSubtleWaterMotion(sample.frame, sample.aligned, bitmap, water) : [];
          if (subtleProposals.length) reason = 'movimento';
          const reviewHints = !reason && broadWater && data.revisaoAutomatica.larvas ?
            await corroborateMovingWaterRegions(bitmap, full, sample, water) : subtleProposals;
          const mayRetry = secondLook && !reason && !reviewHints.length && broadWater && data.revisaoAutomatica.larvas &&
            sample.aligned.length >= 2 && data.tempoVideo - (scan.lastSecondLookHint ?? -Infinity) >= 1.5;
          if (mayRetry) scan.lastSecondLookHint = data.tempoVideo;
          const assistedHints = mayRetry ? await proposeSubtleWaterMotion(sample.frame, sample.aligned, bitmap, water, true) : [];
          const assistedOnly = assistedHints.length > 0;
          if (reason || reviewHints.length || assistedOnly) {
            reviewFrame = { bitmap, data, full, water, areas, larvae, sample, zooms, dirty, reason: reason ?? 'movimento',
              reviewHints, assistedHints, assistedOnly,
              isolatedHint: motionHint ? undefined : isolatedSwimmer,
              partialWaterTrigger: reason === 'movimento' && partialWaterTrigger,
              supplemental: assistedOnly || (reason === 'movimento' &&
                !(stableAnchor || motionInWater || persistentProposal || nearWater ||
                  clusteredCandidates || clusterInPartialWater || isolatedSwimmer)) };
            report('result', larvae, motion, reason ?? 'movimento', missedMotion ? data.revisaoAutomatica.quadroPulado : undefined);
            return;
          }
        }
        report('result', confirmed, motion);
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
    if (reviewFrame?.bitmap !== bitmap) bitmap.close();
    data.referencia?.bitmap?.close();
    data.referenciaAnterior?.bitmap?.close();
    data.referenciaIntermediaria?.bitmap?.close();
  }
};
