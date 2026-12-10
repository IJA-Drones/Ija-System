import { bindRecordedAnalysis } from './openai-video.js';

const WATER = {
  agua_visivel: 'Água visível', possivel_acumulo: 'Possível acúmulo',
  sem_indicios: 'Sem indícios de água', inconclusivo: 'Água inconclusiva',
};
const LARVAE = {
  possivel: 'Possível larva', sem_indicios: 'Sem indícios de larvas', inconclusivo: 'Larvas inconclusivas',
};
const COLORS = { agua_visivel: '#54d9ff', possivel_acumulo: '#ffc857', larva: '#aee75a', foco_larvas: '#aee75a' };
const WAIT_BETWEEN_REQUESTS = 8000;
const FRAME_INTERVAL = 210;

function snapshot(media, canvas) {
  const isVideo = media instanceof HTMLVideoElement;
  const width = isVideo ? media.videoWidth : media.naturalWidth;
  const height = isVideo ? media.videoHeight : media.naturalHeight;
  const scale = Math.min(1, 2048 / Math.max(width, height));
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  canvas.getContext('2d').drawImage(media, 0, 0, canvas.width, canvas.height);
  return {
    tempo_ms: isVideo ? Math.round(media.currentTime * 1000) : 0,
    jpeg: canvas.toDataURL('image/jpeg', .86).split(',')[1],
  };
}

function drawResult(canvas, image, marks) {
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(image, 0, 0);
  drawBoxes(ctx, canvas.width, canvas.height, marks);
}

function drawBoxes(ctx, width, height, marks) {
  const font = Math.max(18, Math.round(width * .022));
  ctx.font = `bold ${font}px sans-serif`;
  ctx.textBaseline = 'top';
  ctx.lineWidth = Math.max(3, width / 320);
  ctx.save();
  for (const { classe, caixa, opacity = 1 } of marks) {
    ctx.globalAlpha = opacity;
    const [x, y, w, h] = caixa.map((v, i) => v * (i % 2 ? height : width));
    const label = classe === 'foco_larvas' ? 'Área com possíveis larvas' :
      classe === 'larva' ? LARVAE.possivel : WATER[classe];
    const labelWidth = ctx.measureText(label).width + 12;
    const labelX = Math.max(0, Math.min(x, width - labelWidth));
    const labelY = y >= font + 5 ? y - font - 5 : y;
    ctx.strokeStyle = ctx.fillStyle = COLORS[classe];
    ctx.strokeRect(x, y, w, h);
    ctx.fillRect(labelX, labelY, labelWidth, font + 5);
    ctx.fillStyle = '#132024';
    ctx.fillText(label, labelX + 6, labelY + 2);
  }
  ctx.restore();
}

export function bindOpenAIAnalysis({ video, photo, stage, url, pauseLocal }) {
  const panel = document.getElementById('larvascan-openai');
  if (!url || !panel) return null;
  const toggle = document.getElementById('larvascan-openai-toggle');
  const status = document.getElementById('larvascan-openai-status');
  const result = document.getElementById('larvascan-openai-result');
  const summary = document.getElementById('larvascan-openai-summary');
  const note = document.getElementById('larvascan-openai-note');
  const canvas = document.getElementById('larvascan-openai-frame');
  const captureCanvas = document.createElement('canvas');
  let operation = null;
  let timer;
  let generation = 0;
  let nextRequest = 0;
  const recording = bindRecordedAnalysis({ video, url, draw: drawBoxes, beforeShow: () => {
    if (operation) stop();
    pauseLocal();
  }, report: frame => {
    status.textContent = frame.observacao;
    result.hidden = true;
  } });

  function mediaReady() {
    if (stage.hidden) return null;
    if (!photo.hidden && photo.naturalWidth) return photo;
    if (!video.hidden && video.videoWidth && !video.seeking && video.readyState >= 2) return video;
    return null;
  }

  function refresh() {
    recording.refresh();
    const media = mediaReady();
    panel.hidden = !media && !operation && result.hidden;
    toggle.disabled = !media && !operation;
    toggle.setAttribute('aria-pressed', String(Boolean(operation)));
    toggle.textContent = operation ? 'Parar OpenAI'
      : media === video && !video.paused && !video.ended ? 'Iniciar OpenAI ao vivo' : 'Analisar quadro com OpenAI';
  }

  function stop(message = '') {
    operation?.controller.abort();
    operation = null;
    clearTimeout(timer);
    status.textContent = message;
    refresh();
  }

  function reset() {
    generation++;
    result.hidden = true;
    recording.reset();
    canvas.width = canvas.height = 1;
    stop();
    panel.hidden = true;
  }

  async function run(task) {
    if (operation !== task) return;
    const media = mediaReady();
    const wait = nextRequest - performance.now();
    if (!media || document.hidden || (task.live && (video.paused || video.ended))) {
      status.textContent = video.ended ? 'A reprodução terminou.' : 'Aguardando a reprodução para analisar.';
      if (video.ended) stop(status.textContent);
      else timer = setTimeout(() => void run(task), 350);
      return;
    }
    if (wait > 0) {
      timer = setTimeout(() => void run(task), wait);
      return;
    }
    const epoch = generation;
    try {
      const quadros = [snapshot(media, captureCanvas)];
      for (let i = 1; task.live && i < 3; i++) {
        await new Promise(resolve => setTimeout(resolve, FRAME_INTERVAL));
        if (operation !== task || epoch !== generation || document.hidden || mediaReady() !== video || video.paused) return;
        const frame = snapshot(video, captureCanvas);
        if (frame.tempo_ms > quadros.at(-1).tempo_ms) quadros.push(frame);
      }
      if (task.live && quadros.length < 2) return;
      const capturedAt = new Date();
      const lastFrame = quadros.at(-1);
      status.textContent = 'Analisando quadros com OpenAI…';
      nextRequest = performance.now() + WAIT_BETWEEN_REQUESTS;
      const response = await fetch(url, {
        method: 'POST', signal: task.controller.signal,
        headers: { 'Content-Type': 'application/json', Accept: 'application/json',
          'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.content || '' },
        body: JSON.stringify({ quadros }),
      });
      const data = await response.json().catch(() => null);
      if (operation !== task || epoch !== generation) return;
      if (!response.ok || !data) {
        throw Error(data?.erro || 'Não foi possível analisar o quadro. Confira sua sessão no IJA.');
      }
      const image = new Image();
      image.src = `data:image/jpeg;base64,${lastFrame.jpeg}`;
      await image.decode();
      if (operation !== task || epoch !== generation) return;
      drawResult(canvas, image, data.marcacoes);
      const when = media === photo ? 'Foto' : video.srcObject
        ? capturedAt.toLocaleTimeString('pt-BR')
        : `${(lastFrame.tempo_ms / 1000).toLocaleString('pt-BR', { maximumFractionDigits: 2 })} s`;
      summary.textContent = `${when} · ${WATER[data.agua]} · ${LARVAE[data.larvas]}`;
      note.textContent = data.observacao;
      result.hidden = false;
      status.textContent = task.live ? 'Quadro analisado. Aguardando a próxima amostra.' : 'Análise concluída.';
    } catch (error) {
      if (operation !== task || epoch !== generation) return;
      stop(error.name === 'SecurityError'
        ? 'O navegador não permitiu capturar quadros desta mídia.' : error.message);
    } finally {
      if (operation === task) {
        if (task.live) timer = setTimeout(() => void run(task), Math.max(350, nextRequest - performance.now()));
        else stop(status.textContent);
      }
    }
  }

  toggle.addEventListener('click', () => {
    if (operation) return stop('Análise com OpenAI pausada.');
    const media = mediaReady();
    if (!media) return;
    operation = {
      live: media === video && !video.paused && !video.ended,
      controller: new AbortController(),
    };
    refresh();
    status.textContent = 'Preparando análise…';
    void run(operation);
  });
  video.addEventListener('seeking', () => {
    generation++;
    result.hidden = true;
    if (operation && !operation.live) stop();
    else refresh();
  });
  for (const event of ['loadeddata', 'seeked', 'playing', 'pause', 'ended']) video.addEventListener(event, refresh);
  photo.addEventListener('load', refresh);
  window.addEventListener('pagehide', reset);
  return { reset, refresh };
}

