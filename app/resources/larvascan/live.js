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

export function createLiveMonitor(video, { statusUrl, workerUrl }) {
  const canvas = document.getElementById('live-overlay');
  const tool = document.getElementById('live-tools');
  const button = document.getElementById('live-toggle');
  const status = document.getElementById('live-status');
  const counts = document.getElementById('live-counts');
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
  let cameraFrame = null;
  let cameraAreas = [];
  let cameraLarvae = [];
  let lastSceneCheck = -Infinity;
  let motionReferences = [];
  let motionCapture = false;
  let motionGeneration = 0;
  let lastMotionCapture = -Infinity;

  function clearMotionReferences() {
    motionGeneration++;
    for (const reference of motionReferences) reference.bitmap.close();
    motionReferences = [];
    lastMotionCapture = -Infinity;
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
      if (motionReferences.length > 3) motionReferences.shift().bitmap.close();
    }).catch(() => {
      // O worker ainda pode usar os quadros anteriores que já processou.
    }).finally(() => { motionCapture = false; });
  }

  function takeMotionReference(request) {
    const offset = reference => request.time - reference.tempoVideo;
    const nearest = motionReferences.filter(reference => reference.geracao === request.seekVersion &&
      offset(reference) >= .065 && offset(reference) <= .35).sort((a, b) =>
      Math.abs(offset(a) - .16) - Math.abs(offset(b) - .16))[0];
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
    if (!source) return;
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
    worker?.terminate();
    worker = null;
    pending = null;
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

  function renderResult(result, requested, fresh) {
    if (sceneContext) renderCameraResult(result, requested, fresh);
    else if (fresh) latest = { ...result, time: requested.time, searchLarvae: requested.searchLarvae };
    const activeStatus = experimental ? 'Modelo experimental ativo' :
      hasLarvaModel ? 'Detecção local ativa' : 'Detecção local de água · Modelo de larvas pendente';
    if (status.textContent !== activeStatus) status.textContent = activeStatus;
    refreshOverlay();
  }

  function tick(now) {
    animation = requestAnimationFrame(tick);
    const time = media === video ? video.currentTime : 0;
    if (latest && Math.abs(time - latest.time) > (sceneContext ? cameraLarvaLag : maxLag)) clearFrame(Boolean(sceneContext));
    const ready = media === video ?
      !video.seeking && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA :
      media.complete && media.naturalWidth > 0;
    if (sceneContext && ready && (cameraAreas.length || cameraLarvae.length) && now - lastSceneCheck >= 100) {
      lastSceneCheck = now;
      updateCameraFrame();
      refreshOverlay();
    }
    const detail = media !== video || (!sceneContext && video.paused);
    const searchLarvae = hasLarvaModel && closeup.checked;
    if (ready && searchLarvae && !detail) captureMotionReference(now, time);
    if (pending || !ready || time === lastTime || now - lastCycle < 120) return;
    lastTime = time;
    lastCycle = now;
    const request = { id: now, time: lastTime, seekVersion, searchLarvae };
    pending = request;
    const runningWorker = worker;
    createImageBitmap(media).then(bitmap => {
      if (worker !== runningWorker) return bitmap.close();
      if (sceneContext) request.scene = sampleScene(sceneContext, bitmap);
      const referencia = searchLarvae && !detail ? takeMotionReference(request) : undefined;
      try {
        runningWorker.postMessage({
          type: 'frame', id: request.id, bitmap, detalhe: detail, buscarLarvas: request.searchLarvae,
          tempoVideo: detail ? undefined : request.time, geracao: request.seekVersion, referencia,
        }, referencia ? [bitmap, referencia.bitmap] : [bitmap]);
      } catch (error) {
        bitmap.close();
        referencia?.bitmap.close();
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

      hasLarvaModel = available.larvas;
      closeup.disabled = !hasLarvaModel;
      experimental = available.experimental === true;
      status.textContent = 'Carregando modelos de detecção…';
      worker = new Worker(workerUrl, { type: 'module' });
      worker.addEventListener('error', () => {
        if (starting === session) stop('O detector local falhou ao iniciar. Confira a instalação e recarregue a página.');
      });
      worker.onmessage = ({ data }) => {
        if (starting !== session) return;
        if (data.type === 'error') return stop(data.message);
        if (data.type === 'ready') {
          if (typeof data.larvas === 'boolean') {
            hasLarvaModel = data.larvas;
            closeup.disabled = !hasLarvaModel;
            if (!hasLarvaModel) closeup.checked = false;
          }
          canvas.hidden = false;
          lastCycle = -Infinity;
          status.textContent = 'Aguardando o primeiro quadro…';
          animation = requestAnimationFrame(tick);
          if (media === video && video.paused && !video.ended) void video.play().catch(() => {});
          return;
        }
        const requested = pending;
        if (!requested || requested.id !== data.id) return;
        if (data.type === 'result') pending = null;
        if (requested.seekVersion !== seekVersion) return;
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
      });
    } catch (error) {
      if (starting === session) stop(error.message || 'Não foi possível iniciar a detecção local.');
    }
  }

  video.addEventListener('seeking', () => {
    seekVersion++;
    lastTime = -1;
    clearMotionReferences();
    clearFrame();
  });
  video.addEventListener('pause', () => {
    lastTime = -1;
    clearMotionReferences();
  });
  video.addEventListener('playing', () => {
    if (latest?.type === 'saved') clearFrame();
  });
  closeup.addEventListener('change', () => {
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
  screen.hidden = !document.fullscreenEnabled;
  screen.addEventListener('click', () => {
    void video.parentElement.requestFullscreen().catch(() => {});
  });

  return {
    show(source = video) {
      media = source;
      sceneContext = null;
      if (media === video && video.srcObject) sceneContext = createSceneContext();
      tool.hidden = false;
      closeup.checked = true;
      closeup.disabled = false;
      closeupOption.hidden = false;
      button.textContent = media === video ? 'Iniciar detecção' : 'Detectar na foto';
      status.textContent = media === video ?
        'Inicie a detecção para acompanhar as marcações.' :
        'Inicie a detecção para marcar a foto.';
    },
    reviewFrame() {
      if (latest?.type !== 'result') return null;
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
      tool.hidden = true;
    },
    pause() {
      if (enabled || !canvas.hidden) stop('Marcações locais pausadas.');
    },
  };
}
