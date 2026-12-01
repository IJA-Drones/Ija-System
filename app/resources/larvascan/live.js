const labelStyles = {
  agua_visivel: { text: 'Água visível', color: '#57d7ff', dark: '#003548' },
  possivel_acumulo: { text: 'Possível acúmulo', color: '#fed15c', dark: '#492f00', dashed: true },
  larva: { text: 'Possível larva', color: '#b9ff72', dark: '#1e3506' },
};
// Uma marcação antiga fica desalinhada em vídeos em movimento, especialmente no drone.
const maxLag = .6;
const cameraAreaLifetime = 2;
const sampleWidth = 48;
const sampleHeight = 36;

function sampleScene(context, source) {
  context.drawImage(source, 0, 0, sampleWidth, sampleHeight);
  const { data } = context.getImageData(0, 0, sampleWidth, sampleHeight);
  const luma = new Uint8Array(sampleWidth * sampleHeight);
  for (let i = 0; i < luma.length; i++) {
    const rgb = 4 * i;
    luma[i] = (data[rgb] + 2 * data[rgb + 1] + data[rgb + 2]) / 4;
  }
  return luma;
}

function matchScene(previous, current) {
  const radius = 4;
  let best = null;
  for (let y = -radius; y <= radius; y++) {
    for (let x = -radius; x <= radius; x++) {
      let difference = 0;
      let samples = 0;
      for (let row = radius; row < sampleHeight - radius; row += 3) {
        for (let col = radius; col < sampleWidth - radius; col += 3) {
          difference += Math.abs(previous[row * sampleWidth + col] - current[(row + y) * sampleWidth + col + x]);
          samples++;
        }
      }
      const error = difference / samples;
      const cost = error + .35 * (Math.abs(x) + Math.abs(y));
      if (!best || cost < best.cost) best = { x, y, cost, error };
    }
  }
  // Um encaixe no limite da busca pode indicar que a câmera já saiu da região.
  if (best.error > 12 || Math.abs(best.x) === radius || Math.abs(best.y) === radius) return null;
  return best;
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
  let cameraAreaFrame = null;
  let cameraAreas = [];
  let lastSceneCheck = -Infinity;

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
    const source = latest ?? cameraAreaFrame;
    if (!source) return;
    const boxes = sceneContext ? [...cameraAreas, ...(latest?.boxes.filter(box => box.label === 'larva') ?? [])] : latest.boxes;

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
    if (!keepCameraAreas) {
      cameraAreaFrame = null;
      cameraAreas = [];
      lastSceneCheck = -Infinity;
    }
    renderCounts();
    draw();
  }

  function stop(message) {
    session++;
    enabled = false;
    if (animation !== null) cancelAnimationFrame(animation);
    animation = null;
    worker?.terminate();
    worker = null;
    pending = null;
    lastTime = -1;
    button.textContent = media === video ? 'Iniciar detecção' : 'Detectar na foto';
    button.setAttribute('aria-pressed', 'false');
    canvas.hidden = true;
    status.textContent = message;
    clearFrame();
  }

  function renderCounts() {
    const result = latest;
    if (!result && !cameraAreas.length) {
      counts.textContent = '';
      return;
    }
    const areas = sceneContext ? cameraAreas : result.boxes;
    const water = areas.filter(box => box.label === 'agua_visivel').length;
    const potential = areas.filter(box => box.label === 'possivel_acumulo').length;
    const larvae = result?.boxes.filter(box => box.label === 'larva').length ?? 0;
    const parts = [`Água: ${water}`, `Possíveis acúmulos: ${potential}`];
    if (hasLarvaModel && closeup.checked) {
      if (result?.examined) {
        if (result.movimento) {
          parts.push(`Possíveis larvas em movimento: ${larvae}`);
          if (result.movimento.unavailable) parts.push('Comparação de movimento indisponível');
          else if (!result.movimento.hasReference) parts.push('Aguardando quadros para comparar');
          else if (result.movimento.candidates && !result.movimento.compared) parts.push('Movimento inconclusivo');
        } else parts.push(`Possíveis larvas: ${larvae}`);
        if (!result.fallback) parts.push(`Áreas verificadas: ${result.examined}/${result.totalRegions ?? water}`);
        parts.push(`Recortes no quadro: ${result.tiles}/${result.totalTiles}`);
      } else {
        parts.push('Buscando larvas…');
      }
    }
    const message = parts.join(' · ');
    if (counts.textContent !== message) counts.textContent = message;
  }

  function refreshCameraAreas() {
    if (!cameraAreaFrame) return;
    const { scene, time, width, height, boxes } = cameraAreaFrame;
    if (video.currentTime - time > cameraAreaLifetime || width !== video.videoWidth || height !== video.videoHeight ||
        video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
      cameraAreaFrame = null;
      cameraAreas = [];
    } else {
      const shift = matchScene(scene, sampleScene(sceneContext, video));
      cameraAreas = shift ? boxes.flatMap(box => {
        const offsetX = box.x + shift.x * width / sampleWidth;
        const offsetY = box.y + shift.y * height / sampleHeight;
        const x = Math.max(0, offsetX);
        const y = Math.max(0, offsetY);
        const w = Math.min(width, offsetX + box.width) - x;
        const h = Math.min(height, offsetY + box.height) - y;
        return w > 0 && h > 0 ? [{ ...box, x, y, width: w, height: h }] : [];
      }) : [];
    }
    renderCounts();
    draw();
  }

  function renderResult(result, requested, fresh) {
    if (sceneContext && requested.scene && !requested.receivedAreas) {
      requested.receivedAreas = true;
      const boxes = result.boxes.filter(box => box.label !== 'larva');
      if (boxes.length) {
        cameraAreaFrame = { scene: requested.scene, time: requested.time, width: result.width, height: result.height, boxes };
      }
      // Um resultado isolado sem água não apaga a área já localizada enquanto a cena coincide.
      refreshCameraAreas();
    }
    if (fresh) latest = { ...result, time: requested.time, searchLarvae: requested.searchLarvae };
    renderCounts();
    const activeStatus = experimental ? 'Modelo experimental ativo' :
      hasLarvaModel ? 'Detecção local ativa' : 'Detecção local de água · Modelo de larvas pendente';
    if (status.textContent !== activeStatus) status.textContent = activeStatus;
    draw();
  }

  function tick(now) {
    animation = requestAnimationFrame(tick);
    const time = media === video ? video.currentTime : 0;
    if (latest && Math.abs(time - latest.time) > maxLag) clearFrame(Boolean(sceneContext));
    const ready = media === video ?
      !video.seeking && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA :
      media.complete && media.naturalWidth > 0;
    if (sceneContext && ready && cameraAreaFrame && now - lastSceneCheck >= 100) {
      lastSceneCheck = now;
      refreshCameraAreas();
    }
    if (pending || !ready || time === lastTime || now - lastCycle < 120) return;
    lastTime = time;
    lastCycle = now;
    const request = { id: now, time: lastTime, seekVersion, searchLarvae: hasLarvaModel && closeup.checked };
    pending = request;
    const runningWorker = worker;
    const detail = media !== video || video.paused;
    createImageBitmap(media).then(bitmap => {
      if (worker !== runningWorker) return bitmap.close();
      if (sceneContext) request.scene = sampleScene(sceneContext, bitmap);
      runningWorker.postMessage({
        type: 'frame', id: request.id, bitmap, detalhe: detail, buscarLarvas: request.searchLarvae,
        tempoVideo: detail ? undefined : request.time, geracao: request.seekVersion,
      }, [bitmap]);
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
        const sameSize = !sceneContext || (data.width === video.videoWidth && data.height === video.videoHeight);
        const fresh = sameSize && (media !== video || Math.abs(video.currentTime - requested.time) <= maxLag);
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
    clearFrame();
  });
  video.addEventListener('pause', () => { lastTime = -1; });
  video.addEventListener('playing', () => {
    if (latest?.type === 'saved') clearFrame();
  });
  closeup.addEventListener('change', () => {
    seekVersion++;
    lastTime = -1;
    clearFrame(Boolean(sceneContext));
    if (enabled && !canvas.hidden && media !== video && animation === null) animation = requestAnimationFrame(tick);
  });
  video.addEventListener('resize', draw);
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
      if (media === video && video.srcObject) {
        const sample = document.createElement('canvas');
        sample.width = sampleWidth;
        sample.height = sampleHeight;
        sceneContext = sample.getContext('2d', { willReadFrequently: true });
      }
      tool.hidden = false;
      closeup.checked = false;
      closeup.disabled = false;
      closeupOption.hidden = false;
      button.textContent = media === video ? 'Iniciar detecção' : 'Detectar na foto';
      status.textContent = media === video ?
        'Inicie a detecção para acompanhar as marcações.' :
        'Inicie a detecção para marcar a foto.';
    },
    reviewFrame() {
      if (latest?.type !== 'result') return null;
      if (media === video && Math.abs(video.currentTime - latest.time) > (sceneContext ? maxLag : .08)) return null;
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
  };
}
