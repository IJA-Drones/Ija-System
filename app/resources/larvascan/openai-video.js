const SAMPLE_STEP = 2;
const MAX_SAMPLES = 90;
const SAMPLE_OFFSETS = [0.52, 0.39, 0.26, 0.13, 0];
const BOX_TOLERANCE_MS = 150;

export function recordedSampleTimes(duration) {
  const count = Math.min(MAX_SAMPLES, Math.max(1, Math.ceil(duration / SAMPLE_STEP)));
  const step = duration / count;
  return Array.from({ length: count }, (_, i) => Math.min(duration - .02, (i + .5) * step))
    .map(time => Math.max(0, time));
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
  let lastResult = null;
  const samples = new Map();

  function available() {
    return !video.hidden && !video.srcObject && video.readyState >= 1 &&
      Number.isFinite(video.duration) && video.duration > 0 && video.currentSrc;
  }

  function refresh() {
    toggle.hidden = !available() && !task;
    toggle.textContent = task ? 'Parar análise do vídeo' : 'Analisar vídeo com OpenAI';
    toggle.setAttribute('aria-pressed', String(Boolean(task)));
  }

  function paint() {
    if (animation !== null) cancelAnimationFrame(animation);
    animation = null;
    let match;
    const now = video.currentTime * 1000;
    if (available() && !video.seeking) {
      for (const frame of samples.values()) {
        if (frame.marcacoes.length && Math.abs(frame.tempo_ms - now) <= BOX_TOLERANCE_MS &&
            (!match || Math.abs(frame.tempo_ms - now) < Math.abs(match.tempo_ms - now))) match = frame;
      }
    }
    if (match !== lastResult) {
      lastResult = match;
      overlay.hidden = !match;
      if (match) {
        overlay.width = video.videoWidth;
        overlay.height = video.videoHeight;
        draw(overlayContext, overlay.width, overlay.height, match.marcacoes);
      }
    }
    if (samples.size && !video.paused && !video.ended) animation = requestAnimationFrame(paint);
  }

  function jump() {
    const frame = picker.value && samples.get(Number(picker.value));
    if (!frame) return;
    beforeShow();
    video.pause();
    video.currentTime = frame.tempo_ms / 1000;
    paint();
    report(frame);
  }

  function show(frame) {
    samples.set(frame.tempo_ms, frame);
    if (!frame.marcacoes.length) return;
    const option = new Option(`${clock(frame.tempo_ms)} · ${label(frame.marcacoes)}`, String(frame.tempo_ms));
    const nextOption = [...picker.options].find(el => el.value && Number(el.value) > frame.tempo_ms);
    picker.add(option, nextOption ?? null);
    picker.hidden = false;
    paint();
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
    const times = recordedSampleTimes(video.duration);
    const pending = new Set();
    let done = 0;
    let failed = 0;
    let missedDetail = 0;
    function update() {
      status.textContent = `Analisando o vídeo · ${done}/${times.length} trechos`;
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
      for (const target of times) {
        if (pending.size >= 2) await Promise.race(pending);
        signal.throwIfAborted();
        const offsets = [...new Set(SAMPLE_OFFSETS.map(offset =>
          Math.round(Math.max(0, target - offset) * 1000)))];
        const quadros = [];
        for (const ms of offsets) quadros.push(await captureAt(reader, ctx, ms / 1000, signal));
        const request = fetch(url, {
          method: 'POST', signal, headers: { 'Content-Type': 'application/json', Accept: 'application/json',
            'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.content || '' },
          body: JSON.stringify({ modo: 'video', quadros }),
        }).then(async response => {
          const result = await response.json().catch(() => null);
          if (!response.ok || !result) throw Error(result?.erro || 'Não foi possível analisar o trecho.');
          if (task === controller && !signal.aborted) {
            missedDetail += Number(result.detalhe_indisponivel === true);
            show(result);
          }
        }).catch(error => {
          if (signal.aborted) return;
          failed++;
          if (failed === done + 1 && failed >= 2) controller.abort(error);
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
      status.textContent = `${times.length - failed}/${times.length} trechos analisados · ${marks} instantes com marcações`
        + (missedDetail ? ` · ${missedDetail} sem análise de movimento` : '');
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
  for (const event of ['playing', 'pause', 'seeked', 'seeking', 'ended']) video.addEventListener(event, paint);
  return { reset, refresh };
}
