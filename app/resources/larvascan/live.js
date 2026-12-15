const labelStyles = {
  agua_visivel: { text: 'Água visível', color: '#57d7ff', dark: '#003548' },
  possivel_acumulo: { text: 'Possível acúmulo', color: '#fed15c', dark: '#492f00', dashed: true },
  larva: { text: 'Possível larva', color: '#b9ff72', dark: '#1e3506' },
};
// Uma marcação antiga fica desalinhada em vídeos em movimento, especialmente no drone.
const maxLag = .6;
const cameraLarvaLag = .75;
const cameraAreaLifetime = 2;
const sampleWidth = 96;
const sampleHeight = 72;
const motionReferenceSize = 1440;
const motionReferenceInterval = 100;
const reviewWitnessOffsets = [-.136, -.10, .10, .14];
const gapWitnessOffsets = [-.267, -.134, -.10, .10, .20];
const extendedReviewOffsets = [-2.5, 2.5, -5, 5];
const reviewCacheLimit = 128;
const pausedReviewMessages = {
  larva: 'Possível larva em movimento. Fazendo o pente-fino no quadro pausado…',
  movimento: 'Movimento compatível com larva. Verificando o quadro pausado…',
  agua: 'Água com indícios de muita sujeira. Fazendo o pente-fino no quadro pausado…',
  grupo: 'Várias possíveis larvas. Confirmando a contagem no quadro pausado…',
};
const secondLookLabels = { possivel_larva: 'possível larva', detrito: 'detrito', inconclusivo: 'inconclusiva' };

function reviewFrameKey(time) {
  return Math.round(time * 1e6);
}

function waitForReviewVideo(reader, event, signal, start) {
  return new Promise((resolve, reject) => {
    function settle(callback) {
      reader.removeEventListener(event, ready);
      reader.removeEventListener('error', failed);
      signal.removeEventListener('abort', failed);
      callback();
    }
    const ready = () => settle(resolve);
    const failed = () => settle(reject);
    if (signal.aborted || reader.error) return failed();
    reader.addEventListener(event, ready);
    reader.addEventListener('error', failed);
    signal.addEventListener('abort', failed);
    try { start?.(); } catch { failed(); }
  });
}

export function createSceneContext() {
  const canvas = document.createElement('canvas');
  canvas.width = sampleWidth;
  canvas.height = sampleHeight;
  return canvas.getContext('2d', { willReadFrequently: true });
}

export function sampleScene(context, source) {
  context.drawImage(source, 0, 0, sampleWidth, sampleHeight);
  const { data } = context.getImageData(0, 0, sampleWidth, sampleHeight);
  const luma = new Uint8Array(sampleWidth * sampleHeight);
  let total = 0;
  for (let i = 0; i < luma.length; i++) {
    const rgb = 4 * i;
    luma[i] = (data[rgb] + 2 * data[rgb + 1] + data[rgb + 2]) / 4;
    total += luma[i];
  }
  return { luma, mean: total / luma.length };
}

function matchScene(previous, current) {
  const radius = 8;
  const exposure = current.mean - previous.mean;
  if (Math.abs(exposure) > 30) return null;
  const costAt = (x, y) => {
    let difference = 0;
    let samples = 0;
    for (let row = radius; row < sampleHeight - radius; row += 4) {
      for (let col = radius; col < sampleWidth - radius; col += 4) {
        difference += Math.abs(previous.luma[row * sampleWidth + col] -
          current.luma[(row + y) * sampleWidth + col + x] + exposure);
        samples++;
      }
    }
    return difference / samples + .22 * (Math.abs(x) + Math.abs(y));
  };
  const still = costAt(0, 0);
  if (still < 2) return { x: 0, y: 0 };
  let best = { x: 0, y: 0, cost: still };
  for (let y = -radius; y <= radius; y++) {
    for (let x = -radius; x <= radius; x++) {
      const cost = costAt(x, y);
      if (cost < best.cost) best = { x, y, cost };
    }
  }
  const { x, y, cost } = best;
  if (cost > 12 || Math.abs(x) === radius || Math.abs(y) === radius) return null;
  const refine = (before, after) => {
    const curvature = before + after - 2 * cost;
    return curvature > 0 ? Math.max(-.5, Math.min(.5, (before - after) / (2 * curvature))) : 0;
  };
  return { x: x + refine(costAt(x - 1, y), costAt(x + 1, y)), y: y + refine(costAt(x, y - 1), costAt(x, y + 1)) };
}

export function sceneDisplacement(previous, current) {
  const shift = matchScene(previous, current);
  return shift && [shift.x / sampleWidth, shift.y / sampleHeight];
}

function translateBoxes(boxes, shift, { width, height }) {
  const dx = shift.x * width / sampleWidth;
  const dy = shift.y * height / sampleHeight;
  return boxes.map(box => ({ ...box, x: box.x + dx, y: box.y + dy }));
}

function overlap(a, b) {
  const width = Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x));
  const height = Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));
  const intersection = width * height;
  return intersection / (a.width * a.height + b.width * b.height - intersection);
}

function mergeCameraAreas(previous, incoming, time) {
  const remaining = [...previous];
  const updated = incoming.map(box => {
    let match = -1;
    let score = .45;
    remaining.forEach((area, index) => {
      const similarity = overlap(area, box);
      if (similarity > score) {
        score = similarity;
        match = index;
      }
    });
    const [area] = match >= 0 ? remaining.splice(match, 1) : [];
    if (area?.label === 'agua_visivel' && box.label === 'possivel_acumulo') return area;
    if (!area || area.label !== box.label) return { ...box, seenAt: time };
    const smooth = key => .55 * area[key] + .45 * box[key];
    return { ...box, x: smooth('x'), y: smooth('y'), width: smooth('width'), height: smooth('height'), seenAt: time };
  });
  return [...updated, ...remaining];
}

function visibleBoxes(boxes, { width, height }) {
  return boxes.flatMap(box => {
    const x = Math.max(0, box.x);
    const y = Math.max(0, box.y);
    const w = Math.min(width, box.x + box.width) - x;
    const h = Math.min(height, box.y + box.height) - y;
    return w > 0 && h > 0 ? [{ ...box, x, y, width: w, height: h }] : [];
  });
}

export function createVideoLarvaCounter() {
  const observations = new Map();
  let total = 0;

  return {
    reset() { observations.clear(); total = 0; },

    update(time, scene, result) {
      const { width, height } = result;
      if (!scene || !(width > 0 && height > 0)) return total;
      const boxes = [];
      for (const box of result.boxes.filter(box => box.label === 'larva' && box.movimento)
        .sort((a, b) => b.score - a.score)) {
        const normalized = { x: box.x / width, y: box.y / height, width: box.width / width, height: box.height / height };
        if (boxes.every(other => overlap(normalized, other) < .45)) boxes.push(normalized);
      }
      if (!boxes.length) return total;

      const slot = Math.round(time * 8);
      const neighbors = Array.from({ length: 17 }, (_, index) => observations.get(slot + index - 8))
        .filter(Boolean).sort((a, b) => Math.abs(time - a.time) - Math.abs(time - b.time)).slice(0, 5);
      const matches = [];
      for (const prior of neighbors) {
        const shift = sceneDisplacement(prior.scene, scene);
        if (!shift) continue;
        const gap = Math.abs(time - prior.time);
        boxes.forEach((box, index) => {
          for (const old of prior.boxes) {
            const dx = box.x + box.width / 2 - (old.x + old.width / 2 + shift[0]);
            const dy = box.y + box.height / 2 - (old.y + old.height / 2 + shift[1]);
            const distance = Math.hypot(dx, dy);
            const size = Math.max(box.width, box.height);
            const oldSize = Math.max(old.width, old.height);
            if (Math.min(size, oldSize) / Math.max(size, oldSize) < .4) continue;
            const reach = Math.min(.075, .7 * Math.max(size, oldSize) + .005 + .038 * gap);
            if (distance <= reach) matches.push({ index, id: old.id, cost: distance / reach + .18 * gap });
          }
        });
      }
      const assigned = new Map();
      const used = new Set();
      for (const { index, id } of matches.sort((a, b) => a.cost - b.cost)) {
        if (assigned.has(index) || used.has(id)) continue;
        assigned.set(index, id);
        used.add(id);
      }
      const tracked = boxes.map((box, index) => ({ ...box, id: assigned.get(index) ?? ++total }));
      const sameFrame = observations.get(slot);
      if (sameFrame?.time === time) tracked.push(...sameFrame.boxes.filter(box => !tracked.some(other => other.id === box.id)));
      observations.set(slot, { time, scene, boxes: tracked });
      return total;
    },
  };
}

export function createLiveMonitor(video, { statusUrl, workerUrl, openaiUrl }) {
  const canvas = document.getElementById('live-overlay');
  const tool = document.getElementById('live-tools');
  const button = document.getElementById('live-toggle');
  const reviewPanel = document.getElementById('live-review');
  const reviewStatus = document.getElementById('live-review-status');
  const resumeButton = document.getElementById('live-resume');
  const skipReviews = document.getElementById('live-skip-reviews');
  const autoReview = document.getElementById('live-auto-review');
  const autoReviewOption = document.getElementById('live-auto-review-option');
  const status = document.getElementById('live-status');
  const counts = document.getElementById('live-counts');
  const videoCount = document.getElementById('live-video-count');
  const screen = document.getElementById('fullscreen-media');
  const closeup = document.getElementById('live-closeup');
  const closeupOption = document.getElementById('live-closeup-option');
  const context = canvas.getContext('2d');
  let enabled = false;
  let worker = null;
  let animation = null;
  let session = 0;
  let seekVersion = 0;
  let lastTime = -1;
  let lastCycle = -Infinity;
  let pending = null;
  let latest = null;
  let hasLarvaModel = false;
  let experimental = false;
  let media = video;
  let sceneContext;
  let videoSceneContext;
  let cameraFrame = null;
  let cameraAreas = [];
  let cameraLarvae = [];
  let lastSceneCheck = -Infinity;
  let motionReferences = [];
  let motionCapture = false;
  let motionGeneration = 0;
  let lastMotionCapture = -Infinity;
  let presentedTime;
  let presentedFrames = [];
  let videoFrameRequest = null;
  let uncheckedFrames = [];
  let previousMotionScene;
  let cameraMotionTime = -Infinity;
  let nextSkippedReview = 0;
  let pausedReview = null;
  let reviewingId = null;
  let nextLarvaReview = 0;
  let nextGroupReview = 0;
  let nextWaterReview = 0;
  let reviewReader;
  let reviewReaderSource;
  let gapCapture;
  let readyGap;
  let nextGapCapture = 0;
  let reviewCacheSource;
  let reviewModelKey;
  const reviewedFrames = new Map();
  const videoLarvae = createVideoLarvaCounter();
  autoReview.checked = true;

  function watchPresentedFrames() {
    if (!videoSceneContext || !video.requestVideoFrameCallback) return;
    videoFrameRequest = video.requestVideoFrameCallback((_now, frame) => {
      if (!video.seeking) {
        presentedTime = frame.mediaTime;
        if (autoReview.checked && !video.paused && presentedFrames.at(-1) !== presentedTime) {
          presentedFrames.push(presentedTime);
          while (presentedFrames.length > 120 || presentedFrames[0] < presentedTime - 2) presentedFrames.shift();
        }
      }
      watchPresentedFrames();
    });
  }

  function clearMotionReferences() {
    motionGeneration++;
    for (const reference of motionReferences) reference.bitmap.close();
    motionReferences = [];
    lastMotionCapture = -Infinity;
    previousMotionScene = undefined;
    cameraMotionTime = -Infinity;
  }

  function captureMotionReference(now, time) {
    if (motionCapture || now - lastMotionCapture < motionReferenceInterval ||
        motionReferences.at(-1)?.tempoVideo === time) return;
    const { videoWidth, videoHeight } = video;
    if (!videoWidth || !videoHeight) return;
    const scale = Math.min(1, motionReferenceSize / Math.max(videoWidth, videoHeight));
    const generation = motionGeneration;
    const seek = seekVersion;
    lastMotionCapture = now;
    motionCapture = true;
    // Guarda quadros intermediários enquanto o worker executa a detecção.
    createImageBitmap(video, {
      resizeWidth: Math.max(1, Math.round(videoWidth * scale)),
      resizeHeight: Math.max(1, Math.round(videoHeight * scale)),
      resizeQuality: 'medium',
    }).then(bitmap => {
      if (generation !== motionGeneration || Math.max(bitmap.width, bitmap.height) > motionReferenceSize) {
        bitmap.close();
        return;
      }
      motionReferences.push({ bitmap, tempoVideo: time, geracao: seek });
      if (motionReferences.length > (sceneContext ? 3 : 7)) motionReferences.shift().bitmap.close();
      if (videoSceneContext && autoReview.checked) {
        const scene = sampleScene(videoSceneContext, bitmap);
        if (previousMotionScene && time - previousMotionScene.time <= .22) {
          const shift = sceneDisplacement(previousMotionScene.scene, scene);
          if (shift && Math.max(Math.abs(shift[0]), Math.abs(shift[1])) >= .043) cameraMotionTime = time;
        }
        previousMotionScene = { time, scene };
      }
    }).catch(() => {
      // O worker ainda pode usar os quadros anteriores que já processou.
    }).finally(() => { motionCapture = false; });
  }

  function takeMotionReference(request, ideal = .16, min = .065, max = .35) {
    const offset = reference => request.time - reference.tempoVideo;
    const nearest = motionReferences.filter(reference => reference.geracao === request.seekVersion &&
      offset(reference) >= min && offset(reference) <= max).sort((a, b) =>
      Math.abs(offset(a) - ideal) - Math.abs(offset(b) - ideal))[0];
    if (nearest) motionReferences.splice(motionReferences.indexOf(nearest), 1);
    return nearest;
  }

  function draw() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const density = Math.min(devicePixelRatio, 2);
    const pixelWidth = Math.round(width * density);
    const pixelHeight = Math.round(height * density);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;

    context.setTransform(density, 0, 0, density, 0, 0);
    context.clearRect(0, 0, width, height);
    const source = cameraFrame ?? latest;
    if (!source || (pausedReview && video.seeking)) return;
    const boxes = cameraFrame ? visibleBoxes([...cameraAreas, ...cameraLarvae], source) : latest.boxes;

    const scale = Math.min(width / source.width, height / source.height);
    const padX = (width - source.width * scale) / 2;
    const padY = (height - source.height * scale) / 2;
    context.font = '600 11px system-ui';
    context.lineJoin = 'round';
    for (const box of boxes) {
      const style = labelStyles[box.label];
      const label = box.movimento ? 'Possível larva em movimento' : style.text;
      const x = padX + box.x * scale;
      const y = padY + box.y * scale;
      const w = box.width * scale;
      const h = box.height * scale;
      context.setLineDash(style.dashed ? [5, 3] : []);
      context.strokeStyle = 'rgba(0,0,0,.75)';
      context.lineWidth = 3.5;
      context.strokeRect(x, y, w, h);
      context.strokeStyle = style.color;
      context.lineWidth = 1.7;
      context.strokeRect(x, y, w, h);

      const labelWidth = Math.ceil(context.measureText(label).width) + 10;
      const labelX = Math.min(x, width - labelWidth);
      const labelY = Math.max(0, y - 17);
      context.fillStyle = style.color;
      context.fillRect(labelX, labelY, labelWidth, 16);
      context.fillStyle = style.dark;
      context.fillText(label, labelX + 5, labelY + 11.5);
    }
  }

  function clearFrame(keepCameraAreas = false) {
    latest = null;
    cameraLarvae = [];
    if (!keepCameraAreas) {
      cameraFrame = null;
      cameraAreas = [];
      lastSceneCheck = -Infinity;
    }
    refreshOverlay();
  }

  function stop(message) {
    session++;
    enabled = false;
    if (animation !== null) cancelAnimationFrame(animation);
    animation = null;
    if (videoFrameRequest !== null) video.cancelVideoFrameCallback(videoFrameRequest);
    videoFrameRequest = null;
    presentedTime = undefined;
    presentedFrames = [];
    worker?.terminate();
    worker = null;
    pending = null;
    clearPlaybackGap();
    nextGapCapture = 0;
    clearPausedReview();
    reviewingId = null;
    if (reviewReader) {
      reviewReader.removeAttribute('src');
      reviewReader.load();
      reviewReader = null;
      reviewReaderSource = null;
    }
    nextLarvaReview = nextGroupReview = nextWaterReview = 0;
    nextSkippedReview = 0;
    uncheckedFrames = [];
    clearMotionReferences();
    lastTime = -1;
    button.textContent = media === video ? 'Iniciar detecção' : 'Detectar na foto';
    button.setAttribute('aria-pressed', 'false');
    canvas.hidden = true;
    status.textContent = message;
    clearFrame();
  }

  function renderCounts() {
    const result = latest;
    const areas = cameraFrame ? visibleBoxes(cameraAreas, cameraFrame) : result?.boxes ?? [];
    if (!result && !areas.length) {
      counts.textContent = '';
      return;
    }
    const water = areas.filter(box => box.label === 'agua_visivel').length;
    const potential = areas.filter(box => box.label === 'possivel_acumulo').length;
    const larvae = cameraFrame ? visibleBoxes(cameraLarvae, cameraFrame).length :
      result?.boxes.filter(box => box.label === 'larva').length ?? 0;
    const parts = [`Água: ${water}`, `Possíveis acúmulos: ${potential}`];
    if (hasLarvaModel && closeup.checked) {
      if (result?.tiles) {
        if (result.movimento) {
          parts.push(`Possíveis larvas em movimento: ${larvae}`);
          if (result.movimento.unavailable) parts.push('Comparação de movimento indisponível');
          else if (!result.movimento.hasReference) parts.push('Aguardando quadros para comparar');
          else if (result.movimento.candidates && !result.movimento.compared) parts.push('Movimento inconclusivo');
        } else parts.push(`Possíveis larvas: ${larvae}`);
        parts.push(`Varredura do quadro: ${result.coverage}/${result.totalTiles} recortes`);
      } else {
        parts.push('Buscando larvas…');
      }
    }
    const message = parts.join(' · ');
    if (counts.textContent !== message) counts.textContent = message;
  }

  function updateCameraFrame() {
    const { currentTime: time, videoWidth: width, videoHeight: height } = video;
    if (cameraFrame?.time === time && cameraFrame.width === width && cameraFrame.height === height) return;
    const scene = sampleScene(sceneContext, video);
    const next = { scene, time, width, height };
    const shift = cameraFrame?.width === width && cameraFrame.height === height &&
      matchScene(cameraFrame.scene, scene);
    if (shift) {
      cameraAreas = translateBoxes(cameraAreas.filter(box => time - box.seenAt <= cameraAreaLifetime), shift, next);
      cameraLarvae = translateBoxes(cameraLarvae, shift, next);
    } else {
      latest = null;
      cameraAreas = [];
      cameraLarvae = [];
    }
    cameraFrame = next;
  }

  function renderCameraResult(result, requested, fresh) {
    if (result.width !== video.videoWidth || result.height !== video.videoHeight ||
        video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
    updateCameraFrame();
    const shift = matchScene(requested.scene, cameraFrame.scene);
    if (shift) {
      const boxes = translateBoxes(result.boxes, shift, cameraFrame);
      if (!requested.receivedAreas && cameraFrame.time - requested.time <= cameraAreaLifetime) {
        requested.receivedAreas = true;
        const areas = boxes.filter(box => box.label !== 'larva');
        cameraAreas = mergeCameraAreas(cameraAreas, areas, requested.time);
      }
      if (fresh && result.type === 'result') {
        latest = { ...result, time: requested.time, searchLarvae: requested.searchLarvae };
        cameraLarvae = boxes.filter(box => box.label === 'larva');
      }
    }
  }

  function refreshOverlay() {
    renderCounts();
    draw();
  }

  function countVideoResult(result, request) {
    if (!videoSceneContext || !request.scene || !request.searchLarvae) return;
    const count = videoLarvae.update(request.time, request.scene, result);
    const message = `Possíveis larvas no vídeo (estimativa): ${count}`;
    if (videoCount.textContent !== message) videoCount.textContent = message;
  }

  function renderResult(result, requested, fresh) {
    if (sceneContext) renderCameraResult(result, requested, fresh);
    else if (fresh) latest = { ...result, time: requested.time, searchLarvae: requested.searchLarvae };
    const activeStatus = experimental ? 'Modelo experimental ativo' :
      hasLarvaModel ? 'Detecção local ativa' : 'Detecção local de água · Modelo de larvas pendente';
    if (status.textContent !== activeStatus) status.textContent = activeStatus;
    refreshOverlay();
  }

  function clearPausedReview() {
    if (pausedReview && reviewingId === pausedReview.id) {
      pausedReview.controller?.abort();
      if (pausedReview.submitted) worker?.postMessage({ type: 'cancel-review', id: reviewingId });
      else reviewingId = null;
    }
    pausedReview = null;
    reviewPanel.hidden = true;
    reviewStatus.textContent = '';
  }

  function syncReviewSource() {
    const source = video.currentSrc;
    if (reviewCacheSource !== source) {
      reviewedFrames.clear();
      reviewCacheSource = source;
    }
    return source;
  }

  function hasMotionEvidence(result) {
    return result.movimento?.hasReference || result.boxes.some(box => box.label === 'larva' && box.movimento);
  }

  function recalledFrame(time, automatic) {
    syncReviewSource();
    const key = reviewFrameKey(time);
    const result = reviewedFrames.get(key);
    if (!result || (automatic && !hasMotionEvidence(result))) return undefined;
    reviewedFrames.delete(key);
    reviewedFrames.set(key, result);
    return result;
  }

  function rememberFrame(time, frame) {
    if ((!frame.count && !frame.movimento?.hasReference) || !frame.boxes) return;
    const key = reviewFrameKey(time);
    const previous = reviewedFrames.get(key);
    if (previous && hasMotionEvidence(previous) && !hasMotionEvidence(frame)) return;
    const { boxes, count, width, height, movimento, groupReviewed, tiles, coverage, totalTiles, segundaLeitura, avaliacoesOpenAI } = frame;
    reviewedFrames.delete(key);
    reviewedFrames.set(key, { boxes, count, width, height, movimento, groupReviewed, tiles, coverage, totalTiles,
      ...(segundaLeitura ? { segundaLeitura } : {}), ...(avaliacoesOpenAI ? { avaliacoesOpenAI } : {}) });
    if (reviewedFrames.size > reviewCacheLimit) reviewedFrames.delete(reviewedFrames.keys().next().value);
  }

  function showPausedReview(request, message) {
    const { id, time, searchLarvae } = request;
    pausedReview = { id, time, searchLarvae, scene: request.scene, automatic: request.autoReview,
      source: syncReviewSource(), scenes: new Map(), inspected: new Set() };
    reviewingId = id;
    reviewStatus.textContent = message;
    reviewPanel.hidden = false;
    resumeButton.disabled = true;
    skipReviews.hidden = !request.autoReview;
  }

  async function captureReviewNeighbors(time, alternateTimes, controller, { expanded = false, gapTimes, used = [] } = {}) {
    const frames = [];
    const deadline = setTimeout(() => controller.abort(), gapTimes ? 1800 : alternateTimes.length ? 5500 : 2500);
    const { signal } = controller;
    try {
      if (!reviewReader || reviewReaderSource !== video.currentSrc) {
        reviewReader = document.createElement('video');
        reviewReader.muted = true;
        reviewReader.preload = 'auto';
        reviewReader.crossOrigin = video.crossOrigin;
        reviewReaderSource = video.currentSrc;
        reviewReader.src = reviewReaderSource;
      }
      const reader = reviewReader;
      if (reader.readyState < 1) await waitForReviewVideo(reader, 'loadedmetadata', signal);
      const scale = Math.min(1, motionReferenceSize / Math.max(reader.videoWidth, reader.videoHeight));
      const small = {
        resizeWidth: Math.max(1, Math.round(reader.videoWidth * scale)),
        resizeHeight: Math.max(1, Math.round(reader.videoHeight * scale)),
        resizeQuality: 'medium',
      };
      async function read(target, { inspect = false, nearby = false, referenceFor, presented = false } = {}) {
        if (signal.aborted || target < 0 || target >= reader.duration ||
            (expanded && (target < time - 5 || target > time + 5))) return;
        const same = frames.find(frame => frame.inspect === inspect && Math.abs(frame.time - target) < .007);
        if (same) {
          if (!frames.some(frame => frame.bitmap === same.bitmap && frame.referenceFor === referenceFor)) {
            frames.push({ ...same, nearby, referenceFor });
          }
          return same.time;
        }
        // Busca um pouco dentro do quadro para evitar voltar ao anterior na fronteira do PTS.
        const seekTime = presented ? target + .004 : target;
        if (reader.seeking || Math.abs(reader.currentTime - seekTime) > (inspect || presented ? .001 : .008) || reader.readyState < 2) {
          await waitForReviewVideo(reader, 'seeked', signal, () => { reader.currentTime = seekTime; });
        }
        if (signal.aborted || reader.seeking || reader.readyState < 2 || Math.abs(reader.currentTime - seekTime) > .05) return;
        const bitmap = inspect ? await createImageBitmap(reader) : await createImageBitmap(reader, small);
        const captured = presented ? target : reader.currentTime;
        frames.push({ time: captured, bitmap, inspect, nearby, referenceFor });
        return captured;
      }
      if (gapTimes) {
        for (const at of [time, ...alternateTimes]) {
          if (await read(at, { inspect: true, presented: gapTimes.includes(at), referenceFor: at }) === undefined) continue;
          for (const offset of gapWitnessOffsets) {
            const target = at + offset;
            const presented = nearestPresentedFrame(gapTimes, target, .023);
            await read(presented ?? target, { presented: presented !== undefined, referenceFor: at });
          }
        }
        return frames;
      }
      if (!expanded) {
        for (const offset of [-.10, -.136, .14, .10, -.23, .29, .215, .53]) {
          if (used.some(at => Math.abs(at - (time + offset)) < .02)) continue;
          await read(time + offset, { nearby: offset < 0 || offset === .10 || offset === .215 });
        }
      }
      // O quadro de uma lacuna precisa chegar acompanhado das referências próximas.
      for (const at of alternateTimes) {
        if (recalledFrame(at, true)) continue;
        const captured = await read(at, { inspect: true, referenceFor: at });
        if (captured === undefined) continue;
        for (const offset of reviewWitnessOffsets) await read(captured + offset, { referenceFor: at });
      }
      if (!expanded) for (const offset of [.81, 1.25, 2.35]) await read(time + offset);
    } catch {
      // Uma leitura interrompida ainda pode aproveitar os quadros que já chegaram.
    } finally {
      clearTimeout(deadline);
    }
    return frames;
  }

  function submitReviewNeighbors(review, neighbors, expanded = false) {
    const transferred = [...new Set(neighbors.map(({ bitmap }) => bitmap))];
    if (pausedReview !== review || review.source !== syncReviewSource()) {
      transferred.forEach(bitmap => bitmap.close());
      return;
    }
    try {
      for (const frame of neighbors) {
        if (!frame.inspect) continue;
        review.inspected.add(reviewFrameKey(frame.time));
        review.scenes.set(frame.time, sampleScene(videoSceneContext, frame.bitmap));
      }
      review.submitted = true;
      worker.postMessage(expanded ? { type: 'review-neighbors', id: review.id, neighbors } :
        { type: 'review', id: review.id, neighbors, expand: Boolean(review.source) }, transferred);
    } catch {
      transferred.forEach(bitmap => bitmap.close());
      if (expanded) worker?.postMessage({ type: 'cancel-review', id: review.id });
      finishPausedReview({ id: review.id, unavailable: true });
    }
  }

  function automaticReviewOptions(time) {
    return {
      larvas: time >= nextLarvaReview, grupo: time >= nextGroupReview, agua: time >= nextWaterReview,
      quadroPulado: time >= nextSkippedReview && time - cameraMotionTime <= .65 ? cameraMotionTime : undefined,
    };
  }

  function nearestPresentedFrame(times, target, tolerance) {
    let nearest;
    for (const time of times) {
      const distance = Math.abs(time - target);
      if (distance > tolerance) continue;
      nearest = time;
      tolerance = distance;
    }
    return nearest;
  }

  function clearPlaybackGap() {
    gapCapture?.abort();
    gapCapture = undefined;
    readyGap?.bitmaps.forEach(bitmap => bitmap.close());
    readyGap = undefined;
  }

  function submitPlaybackGap() {
    if (pending || !readyGap) return false;
    const { request, frames, bitmaps, source, runningWorker, expires } = readyGap;
    readyGap = undefined;
    if (worker !== runningWorker || request.seekVersion !== seekVersion || source !== video.currentSrc ||
        media !== video || video.paused || video.seeking || video.currentTime > expires ||
        !autoReview.checked || !closeup.checked) {
      bitmaps.forEach(bitmap => bitmap.close());
      return false;
    }
    request.id = performance.now();
    try {
      request.scenes = new Map(frames.filter(frame => frame.inspect)
        .map(({ time, bitmap }) => [time, sampleScene(videoSceneContext, bitmap)]));
      pending = request;
      runningWorker.postMessage({
        type: 'gap', id: request.id, tempoVideo: request.time, geracao: request.seekVersion, frames,
      }, bitmaps);
      return true;
    } catch {
      pending = null;
      bitmaps.forEach(bitmap => bitmap.close());
      return false;
    }
  }

  async function recapturePlaybackGap(result, previous) {
    const playhead = video.currentTime;
    if (gapCapture || readyGap || previous.recaptured || !video.currentSrc || video.paused || video.seeking ||
        playhead < nextGapCapture ||
        playhead - previous.time < .32 || !result.movimento?.hasReference) return;
    const water = result.boxes.some(box => box.label === 'agua_visivel' && box.score >= .29 &&
      box.width * box.height >= .045 * result.width * result.height);
    const canInspectLater = water || result.movimento.compared >= 2;
    const earlierGap = previous.priorTime >= 0 ? previous.time - previous.priorTime : 0;
    const canInspectEarlier = earlierGap >= .45 && result.movimento.compared > 0 && result.movimento.candidates > 0;
    if (!canInspectLater && !canInspectEarlier) return;
    const gapTimes = presentedFrames.filter(time => time <= playhead);
    const missed = gapTimes.filter(time => playhead - time >= .10 &&
      time >= nextLarvaReview && !recalledFrame(time, true));
    // Usa dois instantes separados que já passaram e que têm quadros dos dois lados.
    const later = missed.filter(time => time > previous.time);
    const targets = [.167, .10].map(offset => nearestPresentedFrame(later, previous.time + offset, .037));
    const fallback = previous.time + .10;
    const times = canInspectLater ? [...new Set(targets.filter(at => at !== undefined))] : [];
    if (canInspectLater && !times.length && fallback >= nextLarvaReview && !recalledFrame(fallback, true)) {
      times.push(fallback);
    }
    if (earlierGap >= .45 && (canInspectLater || canInspectEarlier)) {
      const earlier = missed.filter(time => time < previous.time && time - previous.priorTime >= .10);
      const distance = Math.min(.46, Math.max(.10, (earlierGap - .65) * 1.1));
      const skippedBefore = nearestPresentedFrame(earlier, previous.time - distance, .037);
      if (skippedBefore !== undefined) {
        if (!canInspectLater || earlierGap >= .90) times.unshift(skippedBefore);
        else times.push(skippedBefore);
      }
    }
    const [time, ...extra] = times;
    if (time === undefined) return;
    const source = video.currentSrc;
    const runningWorker = worker;
    const controller = new AbortController();
    gapCapture = controller;
    nextGapCapture = playhead + 1.6;
    // A leitura auxiliar dos quadros da lacuna deixa a análise do vídeo continuar.
    const frames = await captureReviewNeighbors(time, extra, controller, { gapTimes });
    const bitmaps = [...new Set(frames.map(({ bitmap }) => bitmap))];
    if (gapCapture !== controller) {
      bitmaps.forEach(bitmap => bitmap.close());
      return;
    }
    gapCapture = undefined;
    if (!frames.some(frame => frame.inspect)) {
      bitmaps.forEach(bitmap => bitmap.close());
      return;
    }
    const request = { ...previous, time, recaptured: true };
    readyGap = { request, frames, bitmaps, source, runningWorker, expires: playhead + 1.6 };
    submitPlaybackGap();
  }

  function expandPausedReview(id) {
    const review = pausedReview;
    if (!review || review.id !== id || !review.automatic || review.expanded) return;
    review.expanded = true;
    reviewStatus.textContent = 'Primeira busca inconclusiva. Verificando quadros a até 5 segundos…';
    review.controller = new AbortController();
    const times = extendedReviewOffsets.map(offset => review.time + offset)
      .filter(time => !review.inspected.has(reviewFrameKey(time)) && !recalledFrame(time, true));
    void captureReviewNeighbors(review.time, times, review.controller, { expanded: true })
      .then(neighbors => submitReviewNeighbors(review, neighbors, true));
  }

  function beginPausedReview(result, request) {
    const { time } = request;
    const playhead = video.currentTime;
    showPausedReview(request, pausedReviewMessages[result.reviewReason]);
    if (result.reviewReason === 'agua') nextWaterReview = time + 6;
    else nextLarvaReview = time + 1.5;
    if (result.reviewReason === 'grupo') nextGroupReview = time + 1.5;
    latest = { ...result, time, searchLarvae: request.searchLarvae };
    video.pause();
    const seekTime = request.recaptured ? time + .004 : time;
    if (Math.abs(video.currentTime - seekTime) > .015) {
      pausedReview.seekTarget = seekTime;
      video.currentTime = seekTime;
    }
    refreshOverlay();
    const review = pausedReview;
    review.returnTime = time;
    review.reason = result.reviewReason;
    const alternateTimes = [];
    if (result.reviewReason !== 'agua' && !request.recaptured) {
      const addTime = at => {
        if (alternateTimes.length < 5 && at >= 0 && Math.abs(time - at) >= .045 &&
            !alternateTimes.includes(at) && !recalledFrame(at, true)) {
          alternateTimes.push(at);
        }
      };
      if (result.skippedTime !== undefined) {
        addTime(Math.round(result.skippedTime * 4) / 4);
        nextSkippedReview = time + 2.2;
      }
      // A reprodução continua entre o quadro enviado e a resposta do detector.
      const lastPassed = Math.min(playhead + .18, time + 1.35);
      addTime(Math.floor(lastPassed * 4) / 4);
      addTime(Math.floor((time - .15) * 4) / 4);
      const previous = uncheckedFrames.at(-1);
      if (time - previous <= 1.45) addTime(Math.floor(previous * 4) / 4);
      for (let at = Math.ceil((time + .14) * 4) / 4; at <= lastPassed; at += .25) addTime(at);
    }
    uncheckedFrames = [];
    if (!review.source) submitReviewNeighbors(review, []);
    else {
      review.controller = new AbortController();
      void captureReviewNeighbors(time, alternateTimes, review.controller, { used: result.recapturedReferences })
        .then(neighbors => submitReviewNeighbors(review, neighbors));
    }
  }

  function finishPausedReview(result, reused = false) {
    if (reviewingId !== result.id) return;
    reviewingId = null;
    if (result.cancelled || !pausedReview || pausedReview.id !== result.id || !video.paused ||
        pausedReview.source !== syncReviewSource()) return;
    resumeButton.disabled = false;
    if (result.unavailable) {
      reviewStatus.textContent = 'O pente-fino não foi concluído neste quadro.';
      return;
    }
    const time = Number.isFinite(result.reviewTime) ? result.reviewTime : pausedReview.time;
    if (!reused) {
      const completed = new Map((result.reviewedFrames ?? []).map(frame => [reviewFrameKey(frame.time), frame]));
      if (!completed.has(reviewFrameKey(time))) completed.set(reviewFrameKey(time), { ...result, time });
      for (const frame of completed.values()) {
        rememberFrame(frame.time, frame);
        const scene = frame.time === pausedReview.time ? pausedReview.scene : pausedReview.scenes.get(frame.time);
        countVideoResult(frame, { ...pausedReview, scene, time: frame.time });
      }
    }
    if (time !== pausedReview.time) {
      pausedReview.scene = pausedReview.scenes.get(time);
      pausedReview.time = time;
      pausedReview.seekTarget = time;
      video.currentTime = time;
    }
    latest = { ...result, type: 'result', time: pausedReview.time, searchLarvae: pausedReview.searchLarvae };
    const { count } = result;
    const reviewedUntil = pausedReview.returnTime ?? pausedReview.time;
    if (count && result.movimento) nextLarvaReview = reviewedUntil + 1.5;
    else if (pausedReview.reason === 'movimento') nextLarvaReview = reviewedUntil + .65;
    if (result.groupReviewed) nextGroupReview = reviewedUntil + 1.5;
    const found = count === 1 ? '1 possível larva' : count ? `${count} possíveis larvas` : 'Nenhuma possível larva';
    if (!result.movimento) reviewStatus.textContent = `Busca no quadro inteiro concluída. ${found} pela forma. Movimento não verificado.`;
    else if (count) reviewStatus.textContent = `Busca no quadro inteiro concluída. ${found} com movimento confirmado.`;
    else if (result.movimento.hasReference) reviewStatus.textContent = 'Busca no quadro inteiro concluída. Nenhuma larva com movimento confirmado.';
    else reviewStatus.textContent = 'Busca no quadro inteiro concluída. Faltaram quadros vizinhos para confirmar movimento.';
    if (result.segundaLeitura === 'concluida') {
      const labels = result.avaliacoesOpenAI?.map(({ regiao, classe }) => `região ${regiao} como ${secondLookLabels[classe]}`);
      reviewStatus.textContent += labels?.length ? ` A OpenAI classificou ${labels.join(', ')}.` : ' Revisão pela OpenAI concluída.';
    }
    if (result.segundaLeitura === 'indisponivel') reviewStatus.textContent += ' Revisão pela OpenAI indisponível.';
    if (result.segundaLeitura === 'sem_quadros') reviewStatus.textContent += ' Faltaram quadros comparáveis para a revisão pela OpenAI.';
    refreshOverlay();
  }

  function tick(now) {
    animation = requestAnimationFrame(tick);
    if (pausedReview && pausedReview.source !== syncReviewSource()) clearPausedReview();
    if (pausedReview || reviewingId !== null) return;
    const videoClock = media === video ? video.currentTime : 0;
    const usePresentedTime = videoSceneContext && Number.isFinite(presentedTime) &&
      Math.abs(videoClock - presentedTime) < (video.paused ? .045 : .18);
    const time = usePresentedTime ? presentedTime : videoClock;
    if (latest && Math.abs(time - latest.time) > (sceneContext ? cameraLarvaLag : maxLag)) clearFrame(Boolean(sceneContext));
    const ready = media === video ?
      !video.seeking && !video.ended && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA :
      media.complete && media.naturalWidth > 0;
    if (sceneContext && ready && (cameraAreas.length || cameraLarvae.length) && now - lastSceneCheck >= 100) {
      lastSceneCheck = now;
      updateCameraFrame();
      refreshOverlay();
    }
    const detail = media !== video || (!sceneContext && video.paused);
    const searchLarvae = hasLarvaModel && closeup.checked;
    if (ready && searchLarvae && !detail) captureMotionReference(now, time);
    if (submitPlaybackGap()) return;
    if (pending || !ready || time === lastTime || now - lastCycle < 120) return;
    const priorTime = lastTime;
    lastTime = time;
    lastCycle = now;
    const videoGravado = media === video && !sceneContext;
    const manualReview = videoGravado && detail && searchLarvae;
    const request = { id: now, time: lastTime, priorTime, seekVersion, searchLarvae,
      autoReview: videoGravado && !detail && searchLarvae && autoReview.checked };
    const cached = videoGravado && searchLarvae ? recalledFrame(time, !detail) : undefined;
    if (cached) {
      if (manualReview) {
        showPausedReview(request, 'Carregando a revisão deste quadro…');
        finishPausedReview({ ...cached, id: request.id }, true);
      } else renderResult({ ...cached, type: 'result' }, request, true);
      return;
    }
    pending = request;
    const runningWorker = worker;
    createImageBitmap(media).then(bitmap => {
      if (worker !== runningWorker) return bitmap.close();
      if (manualReview && (!video.paused || video.seeking || seekVersion !== request.seekVersion)) {
        pending = null;
        return bitmap.close();
      }
      if (sceneContext) request.scene = sampleScene(sceneContext, bitmap);
      if (videoSceneContext && searchLarvae) request.scene = sampleScene(videoSceneContext, bitmap);
      const compareMotion = searchLarvae && (!detail || manualReview);
      const referencia = compareMotion ? takeMotionReference(request) : undefined;
      const referenciaAnterior = compareMotion && videoGravado ?
        takeMotionReference(request, .49, .32, .65) : undefined;
      const referenciaIntermediaria = compareMotion && videoGravado ?
        takeMotionReference(request, .37, .23, .47) : undefined;
      const transferred = [bitmap];
      if (referencia) transferred.push(referencia.bitmap);
      if (referenciaAnterior) transferred.push(referenciaAnterior.bitmap);
      if (referenciaIntermediaria) transferred.push(referenciaIntermediaria.bitmap);
      try {
        if (manualReview) {
          pending = null;
          showPausedReview(request, 'Refazendo a busca no quadro inteiro…');
          pausedReview.submitted = true;
          clearFrame();
        }
        runningWorker.postMessage({
          type: 'frame', id: request.id, bitmap, detalhe: detail, buscarLarvas: request.searchLarvae,
          videoGravado, tempoVideo: detail && !manualReview ? undefined : request.time, geracao: request.seekVersion,
          revisaoPausada: manualReview,
          revisaoAutomatica: request.autoReview ? automaticReviewOptions(time) : undefined,
          referencia, referenciaAnterior, referenciaIntermediaria,
        }, transferred);
      } catch (error) {
        bitmap.close();
        referencia?.bitmap.close();
        referenciaAnterior?.bitmap.close();
        referenciaIntermediaria?.bitmap.close();
        throw error;
      }
    }).catch(() => {
      if (worker === runningWorker) stop('O navegador não conseguiu preparar a imagem para detecção.');
    });
  }

  async function start() {
    enabled = true;
    const starting = ++session;
    button.textContent = media === video ? 'Parar marcações' : 'Ocultar marcações';
    button.setAttribute('aria-pressed', 'true');
    status.textContent = 'Verificando modelos locais…';
    try {
      if (!window.Worker || !window.OffscreenCanvas || !window.createImageBitmap || !context) {
        throw new Error('Atualize o navegador para usar a detecção ao vivo.');
      }
      const response = await fetch(statusUrl, { signal: globalThis.AbortSignal?.timeout?.(5000) });
      if (!response.ok) throw new Error('Não foi possível verificar os modelos locais.');
      const available = await response.json();
      if (starting !== session) return;
      if (!available.areas || !available.runtime) throw new Error('Os arquivos do detector estão indisponíveis.');
      const segundaLeitura = available.segundaLeituraOpenAI === true && openaiUrl ? {
        url: openaiUrl, csrf: document.querySelector('meta[name="csrf-token"]')?.content || '',
      } : undefined;
      const modelKey = JSON.stringify([available.versao, available.versaoAproximacao, available.versaoAguaRasa,
        available.limiarLarvas, Boolean(segundaLeitura)]);
      if (reviewModelKey !== modelKey) {
        reviewedFrames.clear();
        reviewModelKey = modelKey;
      }

      hasLarvaModel = available.larvas;
      closeup.disabled = !hasLarvaModel;
      autoReview.disabled = !hasLarvaModel;
      experimental = available.experimental === true;
      status.textContent = 'Carregando modelos de detecção…';
      worker = new Worker(workerUrl, { type: 'module' });
      worker.addEventListener('error', () => {
        if (starting === session) stop('O detector local falhou ao iniciar. Confira a instalação e recarregue a página.');
      });
      worker.onmessage = ({ data }) => {
        if (starting !== session) return;
        if (data.type === 'error') return stop(data.message);
        if (data.type === 'review-progress') {
          if (pausedReview?.id === data.id) {
            reviewStatus.textContent = data.coverage === data.totalTiles ? 'Verificando as marcações encontradas…' :
              `Refazendo a busca no quadro inteiro… ${data.coverage}/${data.totalTiles} recortes`;
          }
          return;
        }
        if (data.type === 'review-second-look') {
          if (pausedReview?.id === data.id) reviewStatus.textContent = 'Conferindo os recortes com a OpenAI…';
          return;
        }
        if (data.type === 'review-expand') return expandPausedReview(data.id);
        if (data.type === 'review-result') return finishPausedReview(data);
        if (data.type === 'ready') {
          if (typeof data.larvas === 'boolean') {
            hasLarvaModel = data.larvas;
            closeup.disabled = !hasLarvaModel;
            autoReview.disabled = !hasLarvaModel;
            if (!hasLarvaModel) closeup.checked = false;
          }
          canvas.hidden = false;
          lastCycle = -Infinity;
          status.textContent = 'Aguardando o primeiro quadro…';
          watchPresentedFrames();
          animation = requestAnimationFrame(tick);
          if (media === video && video.paused) void video.play().catch(() => {});
          return;
        }
        const requested = pending;
        if (!requested || requested.id !== data.id) return;
        if (data.type === 'result') pending = null;
        if (requested.seekVersion !== seekVersion) return;
        if (requested.recaptured) {
          if (!data.reviewReason || !requested.scenes.has(data.recapturedTime)) return;
          requested.time = data.recapturedTime;
          requested.scene = requested.scenes.get(requested.time);
        }
        if (data.type === 'result') countVideoResult(data, requested);
        if (data.reviewReason && requested.autoReview && autoReview.checked && !video.paused && !video.seeking) {
          beginPausedReview(data, requested);
          return;
        }
        if (data.type === 'result' && requested.autoReview && !data.boxes.some(box => box.label === 'larva')) {
          uncheckedFrames = uncheckedFrames.filter(time => requested.time - time < 1.65);
          uncheckedFrames.push(requested.time);
          if (autoReview.checked && media === video) void recapturePlaybackGap(data, requested);
        }
        const fresh = media !== video || Math.abs(video.currentTime - requested.time) <= (sceneContext ? cameraLarvaLag : maxLag);
        if (!fresh && !sceneContext) {
          if (!latest && data.type === 'result') status.textContent = 'Processamento atrasado. Pause o vídeo para marcar o quadro atual.';
          return;
        }
        renderResult(data, requested, fresh);
        if (media !== video && animation !== null) {
          cancelAnimationFrame(animation);
          animation = null;
        }
      };
      worker.postMessage({
        type: 'load', larvas: hasLarvaModel, versao: available.versao,
        versaoAproximacao: available.versaoAproximacao,
        versaoAguaRasa: available.versaoAguaRasa,
        limiarLarvas: available.limiarLarvas,
        segundaLeitura,
      });
    } catch (error) {
      if (starting === session) stop(error.message || 'Não foi possível iniciar a detecção local.');
    }
  }

  video.addEventListener('seeking', () => {
    presentedFrames = [];
    if (pausedReview && Math.abs(video.currentTime - pausedReview.seekTarget) <= .06) return;
    uncheckedFrames = [];
    clearPlaybackGap();
    nextGapCapture = 0;
    presentedTime = undefined;
    clearPausedReview();
    nextLarvaReview = nextGroupReview = nextWaterReview = 0;
    nextSkippedReview = 0;
    seekVersion++;
    lastTime = -1;
    clearMotionReferences();
    clearFrame();
  });
  video.addEventListener('emptied', () => {
    clearPlaybackGap();
    nextGapCapture = 0;
    presentedFrames = [];
    reviewedFrames.clear();
    clearPausedReview();
  });
  video.addEventListener('seeked', () => {
    if (pausedReview) {
      pausedReview.seekTarget = undefined;
      refreshOverlay();
    }
  });
  video.addEventListener('pause', () => {
    clearPlaybackGap();
    lastTime = -1;
    if (sceneContext || !enabled) clearMotionReferences();
  });
  video.addEventListener('ended', () => {
    if (enabled && media === video) stop('Reprodução concluída.');
  });
  video.addEventListener('playing', () => {
    if (pausedReview) {
      clearPausedReview();
      clearFrame();
      status.textContent = 'Analisando vídeo…';
    }
    if (latest?.type === 'saved') clearFrame();
  });
  closeup.addEventListener('change', () => {
    uncheckedFrames = [];
    clearPlaybackGap();
    clearPausedReview();
    seekVersion++;
    lastTime = -1;
    clearMotionReferences();
    clearFrame(Boolean(sceneContext));
    if (enabled && !canvas.hidden && media !== video && animation === null) animation = requestAnimationFrame(tick);
  });
  video.addEventListener('resize', () => {
    if (sceneContext && enabled) {
      seekVersion++;
      lastTime = -1;
      clearMotionReferences();
      clearFrame();
    } else draw();
  });
  if (window.ResizeObserver) new ResizeObserver(draw).observe(video.parentElement);
  button.addEventListener('click', () => {
    if (enabled) stop('Marcações pausadas.');
    else void start();
  });
  function resumePlayback() {
    if (Number.isFinite(pausedReview?.returnTime) && Math.abs(pausedReview.returnTime - pausedReview.time) > .06) {
      pausedReview.seekTarget = pausedReview.returnTime;
      video.currentTime = pausedReview.returnTime;
    }
    void video.play().catch(() => { reviewStatus.textContent = 'Use o controle de reprodução do vídeo para continuar.'; });
  }

  resumeButton.addEventListener('click', resumePlayback);
  autoReview.addEventListener('change', () => {
    if (autoReview.checked) return;
    clearPlaybackGap();
    if (pausedReview?.automatic) resumePlayback();
  });
  skipReviews.addEventListener('click', () => {
    autoReview.checked = false;
    resumePlayback();
  });
  screen.hidden = !document.fullscreenEnabled;
  screen.addEventListener('click', () => {
    void video.parentElement.requestFullscreen().catch(() => {});
  });

  return {
    show(source = video) {
      media = source;
      sceneContext = null;
      if (media === video && video.srcObject) sceneContext = createSceneContext();
      videoSceneContext = media === video && !sceneContext ? createSceneContext() : null;
      videoCount.hidden = !videoSceneContext;
      tool.hidden = false;
      closeup.checked = true;
      closeup.disabled = false;
      closeupOption.hidden = false;
      autoReview.disabled = false;
      autoReviewOption.hidden = media !== video || Boolean(sceneContext);
      button.textContent = media === video ? 'Iniciar detecção' : 'Detectar na foto';
      status.textContent = media === video ?
        'Inicie a detecção para acompanhar as marcações.' :
        'Inicie a detecção para marcar a foto.';
    },
    reviewFrame() {
      if (reviewingId !== null || latest?.type !== 'result') return null;
      if (media === video && Math.abs(video.currentTime - latest.time) > (sceneContext ? cameraLarvaLag : .08)) return null;
      return {
        tempo_ms: media === video ? Math.round(latest.time * 1000) : null,
        busca_larvas: latest.searchLarvae,
        marcacoes: latest.boxes.map(box => ({
          classe: box.label,
          caixa: [box.x / latest.width, box.y / latest.height, box.width / latest.width, box.height / latest.height],
          confianca: box.score, movimento: box.movimento === true,
        })),
      };
    },
    showSaved(record) {
      const width = media === video ? video.videoWidth : media.naturalWidth;
      const height = media === video ? video.videoHeight : media.naturalHeight;
      if (!width || !height) return;
      stop('Marcações salvas neste quadro.');
      latest = { type: 'saved', width, height, boxes: record.marcacoes.map(box => ({
        label: box.classe, x: box.caixa[0] * width, y: box.caixa[1] * height,
        width: box.caixa[2] * width, height: box.caixa[3] * height, movimento: box.movimento,
      })) };
      canvas.hidden = false;
      renderCounts();
      draw();
    },
    reset() {
      stop('');
      reviewedFrames.clear();
      videoLarvae.reset();
      videoCount.textContent = '';
      tool.hidden = true;
    },
    pause() {
      if (enabled || !canvas.hidden) stop('Marcações locais pausadas.');
    },
  };
}
