import { createLiveMonitor } from './live.js';
import { bindOpenAIAnalysis } from './openai-live.js';

const element = (name) => document.getElementById(name);
const config = JSON.parse(element('larvascan-config').textContent);
const video = element('larvascan-video');
const photo = element('larvascan-photo');
const stage = element('larvascan-stage');
const sources = element('larvascan-source');
const cameraButton = element('larvascan-camera');
const cameraLabel = cameraButton.querySelector('span') || cameraButton;
const cameraPicker = element('larvascan-camera-device');
const mediaMessage = element('larvascan-media-message');
const saveButton = element('larvascan-save');
const saveStatus = element('larvascan-save-status');
const history = element('larvascan-history');
const dropzone = element('larvascan-dropzone');
const fileDetails = element('larvascan-file-details');
const fileInfo = element('larvascan-file-info');
const monitor = createLiveMonitor(video, config);
const openai = bindOpenAIAnalysis({ video, photo, stage, url: config.openaiUrl, pauseLocal: monitor.pause });
const number = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
const seconds = new Intl.NumberFormat('pt-BR', { minimumIntegerDigits: 2, maximumFractionDigits: 1 });
let stream;
let objectUrl;
let mediaGeneration = 0;
let saving = null;

function getReviewFrame() {
  const isPhoto = !photo.hidden;
  const media = isPhoto ? photo : video;
  const width = isPhoto ? photo.naturalWidth : video.videoWidth;
  const height = isPhoto ? photo.naturalHeight : video.videoHeight;
  if (stage.hidden || !width || !height || (!isPhoto && (video.seeking || video.readyState < 2))) return null;
  if (!isPhoto) video.pause();
  const saved = monitor.reviewFrame();
  // Em vídeo, só reaproveita propostas do mesmo quadro exibido na revisão.
  const time = isPhoto ? null : Math.round(video.currentTime * 1000);
  const proposals = saved && saved.tempo_ms === time ? saved.marcacoes : [];
  const source = sources ? sources.value : isPhoto ? 'foto_local' : video.srcObject ? 'camera' : 'video_local';
  return { media, width, height, proposals, fonte: source, tempo_ms: time,
    referencia: sources ? config.fontes[source].referencia : null };
}

const reviewButton = element('larvascan-review');
if (config.reviewUrl && reviewButton) {
  reviewButton.disabled = true;
  import('./review.js').then(({ bindTrainingReview }) => {
    bindTrainingReview({
      url: config.reviewUrl,
      group: config.reviewGroup,
      onError: message => { mediaMessage.textContent = message; },
      getFrame: getReviewFrame,
    });
    reviewButton.disabled = false;
  }).catch(() => {
    reviewButton.title = 'Não foi possível carregar a revisão. Recarregue a página para tentar novamente.';
  });
}

function clearMedia() {
  mediaGeneration++;
  openai?.reset();
  monitor.reset();
  stream?.getTracks().forEach(track => track.stop());
  stream = null;
  video.pause();
  video.onloadedmetadata = null;
  video.onseeked = null;
  video.hidden = true;
  video.srcObject = null;
  video.removeAttribute('src');
  video.load();
  photo.onload = null;
  photo.hidden = true;
  photo.removeAttribute('src');
  stage.hidden = true;
  if (objectUrl) {
    URL.revokeObjectURL(objectUrl);
    objectUrl = null;
  }
  cameraPicker.hidden = true;
  cameraButton.disabled = false;
  cameraLabel.textContent = 'Abrir câmera';
  mediaMessage.textContent = '';
  if (saveStatus) saveStatus.textContent = '';
  if (dropzone) {
    dropzone.hidden = false;
    fileDetails.hidden = true;
  }
}

function selectSource(record = null) {
  clearMedia();
  const selected = config.fontes[sources.value];
  cameraButton.hidden = selected.tipo !== 'camera';
  video.hidden = selected.tipo !== 'video';
  photo.hidden = selected.tipo !== 'foto';
  stage.hidden = selected.tipo === 'camera';
  if (selected.tipo === 'camera') return;

  if (selected.tipo === 'video') {
    video.controls = true;
    if (record) {
      video.onloadedmetadata = () => {
        const time = Math.min(video.duration, record.tempo_ms / 1000);
        if (time === video.currentTime) monitor.showSaved(record);
        else {
          video.onseeked = () => { video.onseeked = null; monitor.showSaved(record); };
          video.currentTime = time;
        }
      };
    }
    video.src = selected.url;
    monitor.show(video);
  } else {
    if (record) photo.onload = () => monitor.showSaved(record);
    photo.src = selected.url;
    monitor.show(photo);
  }
}

function showLocalPreview(name, info) {
  dropzone.hidden = true;
  stage.hidden = false;
  fileDetails.hidden = false;
  element('larvascan-file-name').textContent = name;
  fileInfo.textContent = info;
}

function loadLocalFile(file) {
  if (!file) return;
  const isVideo = file.type.startsWith('video/') || /\.(mp4|mov|webm|m4v)$/i.test(file.name);
  const isPhoto = /^image\/(jpeg|png|webp|hei[cf])$/.test(file.type) || /\.(jpe?g|png|webp|hei[cf])$/i.test(file.name);
  if (!isVideo && !isPhoto) {
    mediaMessage.textContent = 'Selecione uma foto JPG, PNG ou WebP ou um vídeo MP4, MOV ou WebM.';
    return;
  }

  clearMedia();
  objectUrl = URL.createObjectURL(file);
  const megabytes = file.size / 1024 ** 2;
  const size = megabytes >= .1 ? `${number.format(megabytes)} MB` : `${number.format(file.size / 1024)} KB`;
  showLocalPreview(file.name, size);
  if (isVideo) {
    video.controls = true;
    video.hidden = false;
    video.onloadedmetadata = () => {
      const time = Math.floor(video.duration * 10) / 10;
      const minutes = String(Math.floor(time / 60)).padStart(2, '0');
      const duration = Number.isFinite(time) ? `${minutes}:${seconds.format(time % 60)} · ` : '';
      fileInfo.textContent = `${duration}${video.videoWidth} × ${video.videoHeight} · ${size}`;
      monitor.show(video);
    };
    video.src = objectUrl;
  } else {
    photo.hidden = false;
    photo.onload = () => {
      fileInfo.textContent = `${photo.naturalWidth} × ${photo.naturalHeight} · ${size}`;
      monitor.show(photo);
    };
    photo.src = objectUrl;
  }
}

async function openCamera(deviceId) {
  clearMedia();
  const current = mediaGeneration;
  cameraButton.disabled = true;
  if (!navigator.mediaDevices?.getUserMedia) {
    mediaMessage.textContent = 'A câmera precisa de uma conexão HTTPS e de permissão no navegador.';
    cameraButton.disabled = false;
    return;
  }
  const device = deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: 'environment' } };
  try {
    const acquired = await navigator.mediaDevices.getUserMedia({ video: { ...device, width: { ideal: 1280 } }, audio: false });
    if (current !== mediaGeneration) {
      acquired.getTracks().forEach(track => track.stop());
      return;
    }
    stream = acquired;
    video.controls = false;
    video.onloadedmetadata = null;
    video.srcObject = stream;
    video.hidden = false;
    stage.hidden = false;
    await video.play();
    if (current !== mediaGeneration) return;
    openai?.refresh();
    const track = stream.getVideoTracks()[0];
    if (dropzone) showLocalPreview(track.label || 'Câmera ao vivo', 'Transmissão local');
    cameraButton.disabled = false;
    cameraLabel.textContent = 'Desligar câmera';
    monitor.show();
    track.addEventListener('ended', () => {
      if (current !== mediaGeneration) return;
      clearMedia();
      mediaMessage.textContent = 'A câmera foi desconectada.';
    }, { once: true });
    const cameras = (await navigator.mediaDevices.enumerateDevices().catch(() => []))
      .filter(item => item.kind === 'videoinput');
    if (current !== mediaGeneration) return;
    cameraPicker.replaceChildren(...cameras.map((camera, index) => new Option(camera.label || `Câmera ${index + 1}`, camera.deviceId)));
    cameraPicker.value = track.getSettings().deviceId || '';
    cameraPicker.hidden = cameras.length < 2;
  } catch (error) {
    if (current !== mediaGeneration) return;
    clearMedia();
    if (error.name === 'NotAllowedError') mediaMessage.textContent = 'Autorize o acesso à câmera no navegador.';
    else if (error.name === 'NotFoundError') mediaMessage.textContent = 'Nenhuma câmera foi encontrada.';
    else mediaMessage.textContent = 'Não foi possível abrir a câmera.';
  }
}

function showHistory() {
  history.replaceChildren();
  if (!config.historico.length) {
    const empty = document.createElement('li');
    empty.className = 'list-group-item px-0 small text-muted';
    empty.textContent = 'Nenhum quadro salvo nesta OS.';
    history.append(empty);
    return;
  }
  for (const row of config.historico.slice(0, 30)) {
    const source = config.fontes[row.fonte];
    const item = document.createElement('li');
    item.className = 'list-group-item px-0 py-2';
    const title = document.createElement('div');
    title.className = 'small fw-semibold';
    const time = row.tempo_ms === null ? '' : ` · ${(row.tempo_ms / 1000).toFixed(2).replace('.', ',')} s`;
    title.textContent = `${source.titulo}${time}`;
    const count = (type) => row.marcacoes.filter(box => box.classe === type).length;
    const results = document.createElement('div');
    results.className = 'small';
    const larvae = row.busca_larvas ? ` · Possíveis larvas: ${count('larva')}` : '';
    results.textContent = `Água: ${count('agua_visivel')} · Possíveis acúmulos: ${count('possivel_acumulo')}${larvae}`;
    const date = document.createElement('div');
    date.className = 'small text-muted';
    date.textContent = new Date(row.criado_em).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' });
    item.append(title, results, date);
    if (source.tipo !== 'camera' && source.referencia === row.referencia) {
      const open = document.createElement('button');
      open.type = 'button';
      open.className = 'btn btn-link btn-sm p-0';
      open.textContent = 'Rever quadro marcado';
      open.addEventListener('click', () => {
        sources.value = row.fonte;
        selectSource(row);
      });
      item.append(open);
    }
    history.append(item);
  }
}

async function saveFrame() {
  const current = mediaGeneration;
  const frame = monitor.reviewFrame();
  if (!frame) {
    saveStatus.textContent = config.fontes[sources.value].tipo === 'video'
      ? 'Pause no ponto de interesse e aguarde a análise do quadro.'
      : 'Aguarde um quadro analisado antes de salvar.';
    return;
  }
  const payload = { ...frame, fonte: sources.value, referencia: config.fontes[sources.value].referencia, modelos: config.modelos };
  const fingerprint = JSON.stringify(payload);
  if (!saving || saving.fingerprint !== fingerprint) saving = { fingerprint, id: crypto.randomUUID(), saved: false };
  if (saving.saved) {
    saveStatus.textContent = 'Este quadro já está salvo.';
    return;
  }
  const operation = saving;
  saveButton.disabled = true;
  saveStatus.textContent = 'Salvando quadro…';
  try {
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
    const response = await fetch(config.saveUrl, { method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, Accept: 'application/json' },
      body: JSON.stringify({ ...payload, id: operation.id }),
    });
    if (!response.ok) throw Error(response.status === 409 ? 'A mídia ou o detector mudou. Reabra esta página.' : 'Falha ao salvar. Tente novamente.');
    const record = await response.json();
    operation.saved = true;
    config.historico.unshift(record);
    showHistory();
    if (current === mediaGeneration) saveStatus.textContent = 'Quadro salvo na OS.';
  } catch (error) {
    if (current === mediaGeneration) saveStatus.textContent = error.message;
  } finally {
    saveButton.disabled = false;
  }
}

video.addEventListener('error', () => {
  if (video.hidden) return;
  openai?.reset();
  const code = video.error?.code;
  if (dropzone) clearMedia();
  mediaMessage.textContent = code === MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED || code === MediaError.MEDIA_ERR_DECODE
    ? 'Este navegador não conseguiu reproduzir o vídeo. Use um navegador compatível com o arquivo ou uma versão MP4 com H.264.'
    : 'Não foi possível carregar o vídeo.';
});
photo.addEventListener('error', () => {
  if (photo.hidden) return;
  openai?.reset();
  if (dropzone) clearMedia();
  mediaMessage.textContent = 'Não foi possível abrir a foto.';
});
cameraButton.addEventListener('click', () => {
  if (stream) clearMedia();
  else void openCamera();
});
cameraPicker.addEventListener('change', () => { if (cameraPicker.value) void openCamera(cameraPicker.value); });
saveButton?.addEventListener('click', () => void saveFrame());
window.addEventListener('pagehide', () => { if (stream || dropzone) clearMedia(); });

if (sources) {
  sources.addEventListener('change', () => selectSource());
  selectSource();
  showHistory();
} else {
  const pick = element('larvascan-pick');
  const fileInput = element('larvascan-file');
  const captureInput = element('larvascan-capture');
  pick.addEventListener('click', () => fileInput.click());
  element('larvascan-capture-button').addEventListener('click', () => captureInput.click());
  for (const input of [fileInput, captureInput]) {
    input.addEventListener('change', () => {
      const file = input.files[0];
      input.value = '';
      loadLocalFile(file);
    });
  }

  window.addEventListener('dragover', event => {
    if (!event.dataTransfer?.types.includes('Files')) return;
    event.preventDefault();
    if (dropzone.contains(event.target)) dropzone.classList.add('is-dragging');
  });
  dropzone.addEventListener('dragleave', event => {
    if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove('is-dragging');
  });
  window.addEventListener('drop', event => {
    const files = event.dataTransfer?.files;
    if (!files?.length) return;
    event.preventDefault();
    dropzone.classList.remove('is-dragging');
    if (!dropzone.contains(event.target)) return;
    if (files.length > 1) mediaMessage.textContent = 'Selecione um arquivo por análise.';
    else loadLocalFile(files[0]);
  });
  element('larvascan-file-remove').addEventListener('click', () => {
    clearMedia();
    pick.focus();
  });
}
