import { createSceneContext, sampleScene, sceneDisplacement } from './live.js';

const SAMPLE_STEP = 2;
const MAX_SAMPLES = 90;
const MOTION_STEP = .4;
const MOTION_HANDOFF_MS = 100;
const SAMPLE_OFFSETS = [0.52, 0.39, 0.26, 0.13, 0];
const AREA_WINDOW_MS = 550;
const LARVA_WINDOW_MS = 260;
const FADE_MS = 100;
const LARVA_TRACK_LIMIT = .02;
const LARVA_TRACK_FADE = .008;

function isLarva(mark) {
  return mark.classe === 'larva' || mark.classe === 'foco_larvas';
}

export function recordedBoxes(frame, time, scene) {
  const distance = Math.abs(frame.tempo_ms - time);
  if (distance >= AREA_WINDOW_MS) return [];
  const offset = frame.scene && scene && sceneDisplacement(frame.scene, scene);
  if (!offset) return [];
  const drift = Math.hypot(...offset);
  return frame.marcacoes.flatMap((mark, index) => {
    const individual = mark.classe === 'larva';
    const limit = individual ? LARVA_WINDOW_MS : AREA_WINDOW_MS;
    if (distance >= limit) return [];
    // A projeção usa o movimento do cenário, com alcance limitado para os sinais de larvas.
    const motionOpacity = isLarva(mark) ? (LARVA_TRACK_LIMIT - drift) / LARVA_TRACK_FADE : 1;
    if (motionOpacity <= 0) return [];
    const [x, y, width, height] = mark.caixa;
    const dx = x + offset[0], dy = y + offset[1];
    const left = Math.max(0, dx), top = Math.max(0, dy);
    const right = Math.min(1, dx + width), bottom = Math.min(1, dy + height);
    if (right <= left || bottom <= top) return [];
    return [{ ...mark, track: `${frame.tempo_ms}/${index}`, caixa: [left, top, right - left, bottom - top],
      opacity: Math.min(1, motionOpacity, (limit - distance) / FADE_MS) }];
  });
}

export function recordedPlaybackBoxes(samples, time, scene) {
  let overview, best, next;
  const distance = frame => frame ? Math.abs(frame.tempo_ms - time) : Infinity;
  for (const sample of samples) {
    const delta = distance(sample);
    if (delta >= AREA_WINDOW_MS) continue;
    if (!sample.motionOnly && delta < distance(overview)) overview = sample;
    if (!sample.marcacoes.some(isLarva)) continue;
    if (delta < distance(best)) [best, next] = [sample, best];
    else if (delta < distance(next)) next = sample;
  }
  const areas = overview ? recordedBoxes(overview, time, scene) : [];
  const water = areas.filter(mark => !isLarva(mark));
  if (!best) return water;
  const larvas = (best === overview ? areas : recordedBoxes(best, time, scene)).filter(isLarva);
  const handoff = (distance(next) - distance(best)) / MOTION_HANDOFF_MS;
  if (handoff >= 1 || !larvas.length) return [...water, ...larvas];

  const adjacent = recordedBoxes(next, time, scene).filter(isLarva);
  if (!adjacent.length) return [...water, ...larvas];
  const fraction = (1 - handoff) / 2;
  const available = new Set(adjacent);
  for (const mark of larvas) {
    const [x, y, w, h] = mark.caixa;
    let neighbor;
    let closest = .012;
    for (const other of available) {
      if (other.classe !== mark.classe) continue;
      const [a, b, width, height] = other.caixa;
      const gap = Math.hypot(x + w / 2 - a - width / 2, y + h / 2 - b - height / 2);
      if (gap < closest) [neighbor, closest] = [other, gap];
    }
    if (neighbor) {
      available.delete(neighbor);
      water.push({ ...mark, caixa: mark.caixa.map((value, i) => value + fraction * (neighbor.caixa[i] - value)),
        opacity: mark.opacity + fraction * (neighbor.opacity - mark.opacity) });
    } else if (handoff > 0) {
      water.push({ ...mark, opacity: mark.opacity * handoff });
    }
  }
  return water;
}

export function stabilizeRecordedLarvae(marks, previous, elapsed) {
  if (!previous.size || elapsed <= 0 || elapsed > 150) return marks;
  const limit = .0002 * elapsed;
  return marks.map(mark => {
    const last = isLarva(mark) && previous.get(mark.track);
    if (!last) return mark;
    const [x, y, w, h] = mark.caixa;
    const [a, b, width, height] = last;
    const motion = Math.hypot(x + w / 2 - a - width / 2, y + h / 2 - b - height / 2);
    if (motion <= limit) return mark;
    const fraction = limit / motion;
    return { ...mark, caixa: last.map((value, i) => value + fraction * (mark.caixa[i] - value)),
      opacity: mark.opacity * fraction };
  });
}

export function recordedSampleTimes(duration) {
  const count = Math.min(MAX_SAMPLES, Math.max(1, Math.ceil(duration / SAMPLE_STEP)));
  const step = duration / count;
  return Array.from({ length: count }, (_, i) => Math.min(duration - .02, (i + .5) * step))
    .map(time => Math.max(0, time));
}

export function recordedScanPlan(duration) {
  const overviewTimes = recordedSampleTimes(duration);
  const lastTime = Math.max(0, duration - .02);
  const plan = new Map();
  let previous = 0;
  function add(time, mode) {
    const ms = Math.round(time * 1000);
    if (mode === 'video' || !plan.has(ms)) plan.set(ms, { time: ms / 1000, mode });
  }
  for (const time of [...overviewTimes, lastTime]) {
    const intervals = Math.ceil((time - previous) / MOTION_STEP);
    for (let i = 1; i < intervals; i++) add(previous + (time - previous) * i / intervals, 'video_movimento');
    add(time, time === lastTime && time !== overviewTimes.at(-1) ? 'video_movimento' : 'video');
    previous = time;
  }
  return [...plan.values()];
}

function waitFor(media, event, signal) {
  return new Promise((resolve, reject) => {
    function done(error) {
      clearTimeout(timer);
      media.removeEventListener(event, ready);
      media.removeEventListener('error', failed);
      signal.removeEventListener('abort', abort);
      if (error) reject(error);
      else resolve();
    }
    const ready = () => done();
    const failed = () => done(Error('Não foi possível ler os quadros deste vídeo.'));
    const abort = () => done(signal.reason);
    const timer = setTimeout(failed, 12000);
    if (signal.aborted) return abort();
    media.addEventListener(event, ready, { once: true });
    media.addEventListener('error', failed, { once: true });
    signal.addEventListener('abort', abort, { once: true });
  });
}

async function captureAt(media, ctx, time, signal) {
  if (Math.abs(media.currentTime - time) > .004 || media.readyState < 2) {
    const seeked = waitFor(media, 'seeked', signal);
    media.currentTime = time;
    await seeked;
  }
  signal.throwIfAborted();
  const { width, height } = ctx.canvas;
  ctx.drawImage(media, 0, 0, width, height);
  const maxBase64Length = 4 * Math.floor((2 * 1024 * 1024) / 3);
  for (const quality of [.94, .84, .72, .56]) {
    const jpeg = ctx.canvas.toDataURL('image/jpeg', quality).split(',')[1];
    if (jpeg?.length <= maxBase64Length) return { tempo_ms: Math.round(time * 1000), jpeg };
  }
  throw Error('O quadro ficou grande demais para analisar.');
}

function label(marks) {
  const kinds = [];
  if (marks.some(m => m.classe === 'foco_larvas')) kinds.push('área com possíveis larvas');
  if (marks.some(m => m.classe === 'larva')) kinds.push('possível larva');
  if (marks.some(m => m.classe === 'agua_visivel')) kinds.push('água visível');
  if (marks.some(m => m.classe === 'possivel_acumulo')) kinds.push('possível acúmulo');
  return kinds.join(' · ');
}

function clock(ms) {
  const seconds = Math.floor(ms / 1000);
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')},${Math.floor(ms % 1000 / 10).toString().padStart(2, '0')}`;
}

export function bindRecordedAnalysis({ video, url, draw, beforeShow, report }) {
  const toggle = document.getElementById('larvascan-openai-video');
  const status = document.getElementById('larvascan-openai-video-status');
  const picker = document.getElementById('larvascan-openai-instantes');
  const overlay = document.getElementById('larvascan-openai-overlay');
  const overlayContext = overlay.getContext('2d');
  let task = null;
  let animation = null;
  let lastPaintedTime = null;
  let previousLarvae = new Map();
  const samples = new Map();
  const sceneContext = createSceneContext();

  function available() {
    return !video.hidden && !video.srcObject && video.readyState >= 1 &&
      Number.isFinite(video.duration) && video.duration > 0 && video.currentSrc;
  }

  function refresh() {
    toggle.hidden = !available() && !task;
    toggle.textContent = task ? 'Parar análise do vídeo' : 'Analisar vídeo com OpenAI';
    toggle.setAttribute('aria-pressed', String(Boolean(task)));
  }

  function paint(force = false) {
    if (animation !== null) cancelAnimationFrame(animation);
    animation = null;
    const now = video.currentTime * 1000;
    if (!samples.size || !available() || video.seeking || video.readyState < 2 || !sceneContext) {
      overlay.hidden = true;
      lastPaintedTime = null;
      previousLarvae.clear();
    } else if (force || lastPaintedTime === null || Math.abs(now - lastPaintedTime) >= 40) {
      const projected = recordedPlaybackBoxes(samples.values(), now, sampleScene(sceneContext, video));
      const marks = lastPaintedTime === null ? projected :
        stabilizeRecordedLarvae(projected, previousLarvae, now - lastPaintedTime);
      previousLarvae = new Map(marks.filter(isLarva).map(mark => [mark.track, mark.caixa]));
      lastPaintedTime = now;
      overlay.hidden = marks.length === 0;
      if (marks.length) {
        const scale = Math.min(1, 1920 / Math.max(video.videoWidth, video.videoHeight));
        const width = Math.round(scale * video.videoWidth), height = Math.round(scale * video.videoHeight);
        if (overlay.width !== width) overlay.width = width;
        if (overlay.height !== height) overlay.height = height;
        overlayContext.clearRect(0, 0, width, height);
        draw(overlayContext, width, height, marks);
      }
    }
    if (samples.size && !video.paused && !video.ended) animation = requestAnimationFrame(() => paint());
  }

  function jump() {
    const frame = picker.value && samples.get(Number(picker.value));
    if (!frame) return;
    beforeShow();
    video.pause();
    video.currentTime = frame.tempo_ms / 1000;
    paint(true);
    report(frame);
  }

  function show(frame) {
    samples.set(frame.tempo_ms, frame);
    paint(true);
    if (!frame.marcacoes.length) return;
    const option = new Option(`${clock(frame.tempo_ms)} · ${label(frame.marcacoes)}`, String(frame.tempo_ms));
    const nextOption = [...picker.options].find(el => el.value && Number(el.value) > frame.tempo_ms);
    picker.add(option, nextOption ?? null);
    picker.hidden = false;
  }

  function reset() {
    task?.abort();
    task = null;
    samples.clear();
    picker.length = 1;
    picker.hidden = true;
    status.textContent = '';
    paint();
    refresh();
  }

  async function analyzeVideo() {
    if (task) {
      task.abort();
      return;
    }
    if (!available()) return;
    reset();
    beforeShow();
    const controller = new AbortController();
    const { signal } = controller;
    task = controller;
    refresh();
    const reader = document.createElement('video');
    reader.preload = 'auto';
    reader.muted = true;
    reader.playsInline = true;
    if (video.crossOrigin) reader.crossOrigin = video.crossOrigin;
    const plan = recordedScanPlan(video.duration);
    const pending = new Set();
    let done = 0;
    let failed = 0;
    let missedDetail = 0;
    function update() {
      status.textContent = `Analisando o vídeo · ${done}/${plan.length} trechos`;
    }
    update();
    try {
      const loaded = waitFor(reader, 'loadeddata', signal);
      reader.src = video.currentSrc;
      await loaded;
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, 3840 / Math.max(reader.videoWidth, reader.videoHeight));
      canvas.width = Math.round(reader.videoWidth * scale);
      canvas.height = Math.round(reader.videoHeight * scale);
      const ctx = canvas.getContext('2d', { alpha: false });
      for (const { time: target, mode } of plan) {
        if (pending.size >= 2) await Promise.race(pending);
        signal.throwIfAborted();
        const offsets = [...new Set(SAMPLE_OFFSETS.map(offset =>
          Math.round(Math.max(0, target - offset) * 1000)))];
        const quadros = [];
        for (const ms of offsets) quadros.push(await captureAt(reader, ctx, ms / 1000, signal));
        const scene = sceneContext && sampleScene(sceneContext, canvas);
        const request = fetch(url, {
          method: 'POST', signal, headers: { 'Content-Type': 'application/json', Accept: 'application/json',
            'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.content || '' },
          body: JSON.stringify({ modo: mode, quadros }),
        }).then(async response => {
          const result = await response.json().catch(() => null);
          if (!response.ok || !result) {
            const error = Error(result?.erro || 'Não foi possível analisar o trecho.');
            if ([401, 403, 503].includes(response.status)) controller.abort(error);
            throw error;
          }
          if (task === controller && !signal.aborted) {
            missedDetail += Number(result.detalhe_indisponivel === true);
            show({ ...result, scene, motionOnly: mode === 'video_movimento' });
          }
        }).catch(() => {
          if (!signal.aborted) failed++;
        }).finally(() => {
          pending.delete(request);
          if (task === controller && !signal.aborted) {
            done++;
            update();
          }
        });
        pending.add(request);
      }
      await Promise.all(pending);
      signal.throwIfAborted();
      const marks = picker.options.length - 1;
      status.textContent = `${plan.length - failed}/${plan.length} trechos analisados · ${marks} instantes com marcações`
        + (missedDetail ? ` · ${missedDetail} com análise de movimento incompleta` : '');
      const larva = [...samples.values()].filter(frame => frame.larvas === 'possivel' &&
        frame.marcacoes.some(m => m.classe === 'larva' || m.classe === 'foco_larvas'))
        .sort((a, b) => a.tempo_ms - b.tempo_ms)[0];
      if (larva && video.paused) {
        picker.value = String(larva.tempo_ms);
        jump();
      }
    } catch (error) {
      if (task === controller) status.textContent = error?.name === 'AbortError' ?
        'Análise interrompida. As marcações concluídas continuam disponíveis.' :
        error?.message || 'Não foi possível analisar o vídeo.';
    } finally {
      reader.removeAttribute('src');
      reader.load();
      if (task === controller) {
        task = null;
        refresh();
      }
    }
  }

  toggle.addEventListener('click', () => void analyzeVideo());
  picker.addEventListener('change', jump);
  for (const event of ['loadedmetadata', 'loadeddata', 'emptied']) video.addEventListener(event, refresh);
  for (const event of ['playing', 'pause', 'seeked', 'seeking', 'ended']) video.addEventListener(event, () => paint(true));
  return { reset, refresh };
}
