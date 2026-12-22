(function () {
  'use strict';
  var root = document.getElementById('videoUploadMonitor');
  if (!root) return;
  var rows = document.getElementById('monitorRows');
  var queueRows = document.getElementById('monitorPending');
  var metrics = document.querySelectorAll('[data-monitor-filter]');
  var slots = document.getElementById('monitorSlots');
  var clear = document.getElementById('monitorClear');
  var prev = document.getElementById('monitorPrev');
  var nextPage = document.getElementById('monitorNext');
  var page = 0, pageSize = 10, generatedAt = 0;
  var entries = new Map();
  var empty = document.getElementById('monitorEmpty');
  var updated = document.getElementById('monitorUpdated');
  var failure = document.getElementById('monitorFailure');
  var refresh = document.getElementById('monitorRefresh');
  var search = document.getElementById('monitorSearch');
  var filter = document.getElementById('monitorFilter');
  var resumeForm = document.getElementById('monitorResume');
  var resumeFile = document.getElementById('monitorResumeFile');
  var resumeStatus = document.getElementById('monitorResumeStatus');
  var stopStatus = document.getElementById('monitorStopStatus');
  var awaitingStop, confirmingStop = false;
  var stopping = new Set();
  var selectedResume, verifying = false;
  var items = [], busy = false, timer, stopped = false, controller;
  var labels = {
    waiting: 'Na fila', active: 'Recebendo vídeo', processing: 'Processando', inactive: 'Sem atualização',
    stalled: 'Sem partes novas', cancelling: 'Interrompendo', cancelled: 'Interrompido',
    success: 'Concluído', error: 'Com erro'
  };
  var dates = new Intl.DateTimeFormat('pt-BR', {
    timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit'
  });
  var clock = new Intl.DateTimeFormat('pt-BR', {timeZone: 'America/Sao_Paulo', timeStyle: 'medium'});

  function element(tag, text, className) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  }
  function detail(parent, text, extra) {
    if (text) parent.appendChild(element('span', text, 'monitor-secondary' + (extra ? ' ' + extra : '')));
  }
  function bytes(value) {
    if (!Number.isFinite(value)) return 'Tamanho indisponível';
    return (value / 1048576).toLocaleString('pt-BR', {maximumFractionDigits: 1}) + ' MB';
  }
  function duration(seconds) {
    var total = Math.max(0, Math.floor(seconds));
    var hours = Math.floor(total / 3600);
    var minutes = Math.floor((total % 3600) / 60);
    var remaining = total % 60;
    return (hours ? hours + ' h ' : '') + (hours || minutes ? minutes + ' min ' : '') + remaining + ' s';
  }
  function icon(name) {
    var node = element('i', null, 'bi bi-' + name);
    node.setAttribute('aria-hidden', 'true');
    return node;
  }
  function stamp(time) {
    var date = new Date(time * 1000);
    return Number.isFinite(time) && time > 0 && Number.isFinite(date.getTime()) ? dates.format(date) : '—';
  }
  function occupied(item) {
    return ['active', 'processing', 'cancelling'].includes(item.queue_state);
  }
  function pending(item) {
    return occupied(item) || item.queue_state === 'waiting';
  }
  function normalize(text) {
    return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('pt-BR');
  }
  function matches(item, term) {
    var state = filter.value;
    var passes = state === 'all' || state === item.status ||
      (state === 'occupied' && occupied(item)) ||
      (state === 'attention' && ['inactive', 'stalled', 'error'].includes(item.status)) ||
      (state === 'ongoing' && ['active', 'processing', 'stalled', 'cancelling'].includes(item.status));
    if (!passes || !term) return passes;
    return normalize([item.sender_name, item.sender_pilot, item.os_pilot, 'OS ' + item.os_id,
      item.team_name, item.municipality, item.file_name].join(' ')).includes(term);
  }
  function canStop(item) {
    return ['waiting', 'active', 'processing'].includes(item.queue_state) &&
      ['waiting', 'active', 'processing', 'inactive', 'stalled'].includes(item.status);
  }
  function showStopStatus(item, message, style) {
    awaitingStop = style === 'info' ? item.id : null;
    stopStatus.textContent = 'OS ' + item.os_id + ' · ' + message;
    stopStatus.className = 'alert alert-' + style + ' mb-3';
    stopStatus.hidden = false;
  }
  function hideResume() {
    resumeForm.hidden = true;
    resumeFile.value = '';
    selectedResume = null;
  }
  async function stopUpload(item) {
    if (confirmingStop || stopping.has(item.id) || (verifying && selectedResume?.id === item.id)) return;
    var title = 'Interromper o envio da OS ' + item.os_id + '?';
    var text = (item.file_name ? 'O envio de “' + item.file_name + '”' : 'Este envio') +
      ' não será retomado automaticamente. O servidor descartará as partes temporárias sem apagar o original no aparelho.';
    var confirmed = false, accepted = false, timeout;
    confirmingStop = true;
    try {
      confirmed = window.Swal ? (await window.Swal.fire({
        titleText: title, text: text, icon: 'warning', showCancelButton: true,
        confirmButtonText: 'Interromper envio', cancelButtonText: 'Voltar',
        reverseButtons: true, focusCancel: true, buttonsStyling: false,
        customClass: {
          popup: document.body.classList.contains('dark-mode') ? 'swal2-dark-mode' : '',
          confirmButton: 'btn btn-danger ms-2', cancelButton: 'btn btn-outline-secondary'
        }
      })).isConfirmed : window.confirm(title + '\n\n' + text);
    } finally {
      confirmingStop = false;
    }
    if (!confirmed) return;
    stopping.add(item.id);
    if (selectedResume?.id === item.id) hideResume();
    showStopStatus(item, 'Solicitando interrupção…', 'info');
    render();
    try {
      var abort = new AbortController();
      timeout = setTimeout(function () { abort.abort(); }, 15000);
      var response = await fetch(root.dataset.stopUrl.replace('SESSION_ID', encodeURIComponent(item.id)), {
        method: 'POST', credentials: 'same-origin', mode: 'same-origin', cache: 'no-store', signal: abort.signal,
        headers: {'Accept': 'application/json', 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.content || ''}
      });
      if (response.redirected) {
        showStopStatus(item, 'Sua sessão expirou. Entre novamente para interromper o envio.', 'warning');
        return;
      }
      var data = await response.json();
      accepted = response.ok && data.success === true && ['cancelled', 'cancelling'].includes(data.status);
      if (!accepted) {
        showStopStatus(item, data.error || 'Não foi possível interromper o envio.', 'warning');
      } else if (data.status === 'cancelling') {
        showStopStatus(item, data.message || 'Interrupção solicitada. Aguarde a confirmação do servidor.', 'info');
      } else {
        showStopStatus(item, data.message || 'Envio interrompido.', 'success');
      }
    } catch (error) {
      showStopStatus(item, 'Não foi possível confirmar a interrupção. Confira a situação do envio antes de tentar novamente.', 'warning');
    } finally {
      clearTimeout(timeout);
      // A refresh started before this POST can still return the old row.
      if (!accepted) { stopping.delete(item.id); render(); }
      load();
    }
  }
  function senderLabel(item) {
    var pilot = item.sender_pilot || item.sender_name;
    return item.team_name && item.team_name !== pilot ? pilot + ' · ' + item.team_name : pilot;
  }
  function badge(item) {
    var label = labels[item.status] || 'Situação indisponível';
    var node = element('span', label, 'vm-badge');
    if (item.queue_position) node.textContent += ' · ' + item.queue_position + 'º';
    return node;
  }
  function activityLabel(item) {
    var stalled = item.status === 'stalled';
    var last = stalled ? item.last_part_at : item.last_activity;
    if (!Number.isFinite(last) || last <= 0) return 'Sinal indisponível';
    var minutes = Math.floor((generatedAt - last) / 60);
    if (minutes < 1) return 'Sinal agora';
    var elapsed = minutes + ' min';
    if (minutes >= 60) {
      elapsed = Math.floor(minutes / 60) + ' h' + (minutes % 60 ? ' ' + minutes % 60 + ' min' : '');
    }
    if (minutes >= 1440) elapsed = Math.floor(minutes / 1440) + ' d';
    return (stalled ? 'Última parte há ' : item.status === 'inactive' ? 'Sem sinal há ' : 'Sinal há ') + elapsed;
  }
  function progressBar(item) {
    var progress = element('span', null, 'vm-progress');
    var phase = item.progress_label || 'Recebimento no servidor';
    if (item.queue_state === 'waiting') phase = item.queue_position ? 'Aguardando vaga' : 'Aguardando retomada';
    if (item.status === 'cancelling') phase = 'Aguardando interrupção';
    progress.appendChild(element('span', phase));
    if (!Number.isFinite(item.progress)) {
      progress.appendChild(element('span', 'Progresso indisponível'));
      return progress;
    }
    var percentage = Math.max(0, Math.min(100, item.progress));
    progress.appendChild(element('strong', percentage.toLocaleString('pt-BR', {maximumFractionDigits: 1}) + '%'));
    var track = element('span', null, 'vm-track');
    track.setAttribute('role', 'progressbar');
    track.setAttribute('aria-label', 'OS ' + item.os_id + ' · ' + phase);
    track.setAttribute('aria-valuemin', '0');
    track.setAttribute('aria-valuemax', '100');
    track.setAttribute('aria-valuenow', String(percentage));
    var bar = element('span');
    bar.style.width = percentage + '%';
    track.appendChild(bar);
    progress.appendChild(track);
    return progress;
  }
  function queueSummary(item) {
    var top = element('span', null, 'vm-top');
    var identity = element('span', null, 'vm-id');
    identity.append(element('strong', 'OS ' + item.os_id), element('span', senderLabel(item), 'vm-clip'));
    top.append(icon('camera-video'), identity, badge(item));
    var bottom = element('span', null, 'vm-bottom');
    var complete = item.total_bytes && item.received_bytes === item.total_bytes;
    var volume = bytes(item.total_bytes || null);
    if (Number.isFinite(item.received_bytes) && item.total_bytes) {
      volume = complete ? volume + ' recebidos' : bytes(item.received_bytes) + ' de ' + volume;
    }
    var toggle = element('span', 'Detalhes', 'vm-toggle');
    toggle.appendChild(icon('chevron-down'));
    bottom.append(element('span', volume), element('span', activityLabel(item), 'vm-signal'), toggle);
    return [top, progressBar(item), bottom];
  }
  function historySummary(item) {
    var file = element('span', null, 'vm-id');
    file.append(icon('file-earmark-play'), element('strong', 'OS ' + item.os_id),
      element('span', item.file_name || 'Nome indisponível', 'vm-clip'));
    var sender = element('span', null, 'vm-sender');
    var pilot = item.sender_pilot || item.sender_name;
    sender.appendChild(element('span', pilot, 'vm-clip'));
    detail(sender, item.team_name && item.team_name !== pilot ? item.team_name : item.municipality, 'vm-clip');
    var elapsed = element('span', Number.isFinite(item.duration_seconds) ? duration(item.duration_seconds) : '—', 'vm-total');
    return [file, sender, badge(item), elapsed, element('span', stamp(item.last_activity), 'vm-last'), icon('chevron-down')];
  }
  function facts(item) {
    var info = element('div', null, 'vm-facts');
    function fact(label, value, name) {
      var group = element('div', null, name);
      group.append(element('small', label), element('span', value || '—'));
      info.appendChild(group);
      return group;
    }
    var file = fact('Arquivo', item.file_name || 'Nome indisponível', 'vm-file');
    detail(file, bytes(item.total_bytes || null));
    var sender = fact('Piloto / equipe', senderLabel(item));
    if (item.sender_pilot && item.sender_name !== item.sender_pilot) detail(sender, 'Conta de envio · ' + item.sender_name);
    if (item.os_pilot && item.os_pilot !== item.sender_pilot) detail(sender, 'Piloto da OS · ' + item.os_pilot);
    detail(sender, item.municipality);
    var stage = fact('Etapa', item.progress_label);
    if (item.queue_position) detail(stage, 'Posição ' + item.queue_position + ' da fila');
    if (Number.isFinite(item.received_bytes) && item.total_bytes) {
      detail(stage, bytes(item.received_bytes) + ' de ' + bytes(item.total_bytes) + ' recebidos');
    }
    if (!pending(item) && Number.isFinite(item.progress)) detail(stage, item.progress.toLocaleString('pt-BR') + '%');
    var started = stamp(item.started_at);
    detail(fact('Início', started, 'vm-start'), started === '—' ? 'Horário não registrado' : item.start_label);
    var hasDuration = Number.isFinite(item.duration_seconds);
    var elapsed = fact('Duração', hasDuration ? duration(item.duration_seconds) : '—', 'vm-duration');
    if (hasDuration) {
      var elapsedLabel = 'Tempo decorrido';
      if (item.status === 'success') elapsedLabel = item.duration_scope === 'queue' ? 'Tempo total' : 'Total do processamento';
      else if (item.status === 'error') elapsedLabel = 'Até o último registro';
      else if (item.status === 'cancelled') elapsedLabel = 'Até a interrupção';
      else if (item.status === 'inactive') elapsedLabel = 'Até a última atividade';
      detail(elapsed, elapsedLabel);
      detail(elapsed, item.duration_scope === 'queue' ? 'Inclui espera na fila' : 'Desde o processamento');
    } else detail(elapsed, 'Duração indisponível');
    var activity = fact('Último sinal · Brasília', stamp(item.last_activity), 'vm-activity');
    if (Number.isFinite(item.last_part_at) && item.last_part_at > 0) {
      detail(activity, 'Última parte confirmada em ' + stamp(item.last_part_at));
    }
    return info;
  }
  function canResume(item) {
    return item.status === 'inactive' && ['active', 'waiting'].includes(item.queue_state) &&
      Number.isFinite(item.received_bytes) && !stopping.has(item.id);
  }
  function openResume(item) {
    if (verifying || !canResume(item)) return;
    selectedResume = item;
    resumeForm.hidden = false;
    resumeFile.value = '';
    document.getElementById('monitorResumeTitle').textContent = 'Selecione o original da OS ' + item.os_id;
    resumeStatus.textContent = item.received_bytes
      ? 'O arquivo será comparado com as partes gravadas.'
      : 'Este envio ainda está em 0 MB. Selecione o arquivo original para enviar o vídeo inteiro.';
    resumeFile.focus();
  }
  function actions(entry) {
    var item = entry.item;
    var controls = element('div', null, 'vm-actions');
    if (item.status === 'success') {
      var video = element('a', 'Ver vídeo atual da OS', 'vm-button');
      video.href = root.dataset.videoUrl.replace('OS_ID', encodeURIComponent(item.os_id));
      video.setAttribute('aria-label', 'Ver vídeo atual da OS ' + item.os_id + ' em nova aba');
      video.target = '_blank';
      video.rel = 'noopener';
      video.appendChild(icon('box-arrow-up-right'));
      controls.appendChild(video);
    }
    if (resumeForm && canResume(item)) {
      var resume = element('button', 'Retomar com o arquivo original', 'vm-button vm-primary');
      resume.type = 'button';
      resume.setAttribute('aria-label', 'Retomar com o arquivo original da OS ' + item.os_id);
      resume.disabled = verifying;
      resume.addEventListener('click', function () { openResume(entry.item); });
      controls.appendChild(resume);
    }
    if (canStop(item)) {
      var stop = element('button', stopping.has(item.id) ? 'Interrompendo…' : 'Interromper envio', 'vm-button vm-danger');
      stop.type = 'button';
      stop.disabled = stopping.has(item.id) || (verifying && selectedResume?.id === item.id);
      stop.setAttribute('aria-label', (stopping.has(item.id) ? 'Interrompendo' : 'Interromper') + ' envio da OS ' + item.os_id);
      stop.addEventListener('click', function () { return stopUpload(entry.item); });
      controls.appendChild(stop);
    }
    return controls;
  }

  // Keep each disclosure and its focused controls alive during automatic refreshes.
  function updateEntry(item) {
    var entry = entries.get(item.id);
    if (!entry) {
      entry = {node: element('details'), summary: element('summary'), body: element('div', null, 'vm-body')};
      entry.node.append(entry.summary, entry.body);
      entries.set(item.id, entry);
    }
    entry.item = item;
    entry.node.className = 'vm-entry vm-' + (labels[item.status] ? item.status : 'waiting');
    entry.summary.replaceChildren(...(pending(item) ? queueSummary(item) : historySummary(item)));
    var controlKey = [canStop(item), canResume(item), item.status === 'success', stopping.has(item.id), verifying].join();
    if (entry.controlKey !== controlKey) {
      if (entry.actions) entry.actions.remove();
      entry.actions = actions(entry);
      entry.node.appendChild(entry.actions);
      entry.controlKey = controlKey;
    }
    entry.body.replaceChildren(facts(item));
    if (item.queue_state === 'processing' && item.status === 'inactive') {
      detail(entry.body, 'O servidor já recebeu o arquivo. Confira o processamento e o vínculo na OS antes de interromper. A interrupção descarta a cópia temporária.', 'vm-note vm-inactive');
    } else if (item.status !== 'success') {
      detail(entry.body, item.message, 'vm-note');
    }
    detail(entry.body, item.error, 'vm-note vm-error');
    detail(entry.body, item.notice, 'vm-note vm-inactive');
    return entry.node;
  }
  function reconcile(container, list) {
    var next = container.firstElementChild;
    list.forEach(function (item) {
      var node = updateEntry(item);
      if (node !== next) container.insertBefore(node, next);
      next = node.nextElementSibling;
    });
  }
  function render() {
    var term = normalize(search.value.trim()).replace(/^os\s*#?\s*(?=\d)/, 'os ');
    var visible = items.filter(function (item) { return matches(item, term); });
    var queue = visible.filter(pending);
    var history = visible.filter(function (item) { return !pending(item); });
    var historyOnly = !queue.length && history.length > 0;
    document.getElementById('monitorHeading').textContent = historyOnly ? 'Histórico' : queue.length ? 'Fila de envios' : 'Envios';
    document.getElementById('monitorCount').textContent = historyOnly ? history.length : queue.length;
    document.getElementById('monitorHistoryCount').textContent = history.length;
    document.getElementById('monitorHistoryHeading').hidden = !queue.length;
    document.getElementById('monitorHistory').hidden = !history.length;
    queueRows.hidden = !queue.length;
    page = Math.min(page, Math.max(0, Math.ceil(history.length / pageSize) - 1));
    var start = page * pageSize;
    var slice = history.slice(start, start + pageSize);
    document.getElementById('monitorPages').hidden = history.length <= pageSize;
    var range = document.getElementById('monitorRange');
    var rangeText = history.length ? (start + 1) + '–' + (start + slice.length) + ' de ' + history.length : '';
    if (range.textContent !== rangeText) range.textContent = rangeText;
    prev.disabled = !page;
    nextPage.disabled = start + pageSize >= history.length;
    var shown = new Set(queue.concat(slice).map(function (item) { return item.id; }));
    entries.forEach(function (entry, id) {
      if (!shown.has(id)) {
        entry.node.remove();
        entries.delete(id);
      }
    });
    reconcile(queueRows, queue);
    reconcile(rows, slice);
    clear.hidden = !term && filter.value === 'all';
    metrics.forEach(function (metric) {
      metric.setAttribute('aria-pressed', String(metric.dataset.monitorFilter === filter.value));
    });
    empty.hidden = visible.length > 0;
    if (!empty.hidden) {
      var message = clear.hidden ? 'Nenhum envio registrado.' : 'Nenhum envio corresponde à busca ou à situação selecionada.';
      if (empty.textContent !== message) empty.textContent = message;
    }
  }
  function schedule() {
    clearTimeout(timer);
    if (!stopped && !document.hidden) timer = setTimeout(load, 5000);
  }
  async function load() {
    if (busy || stopped) return;
    clearTimeout(timer);
    busy = true; refresh.disabled = true;
    controller = new AbortController();
    var timeout = setTimeout(function () { controller.abort(); }, 10000);
    try {
      var response = await fetch(root.dataset.url, {
        method: 'GET', cache: 'no-store', credentials: 'same-origin', mode: 'same-origin',
        headers: {'Accept': 'application/json'}, signal: controller.signal
      });
      if (response.redirected || !response.ok) throw new Error('monitor_unavailable');
      var data = await response.json();
      if (!Array.isArray(data.items) || !data.counts || !Number.isFinite(data.generated_at) ||
          !Number.isSafeInteger(data.max_active) || data.max_active < 1) throw new Error('monitor_invalid');
      if (stopped) return;
      generatedAt = data.generated_at;
      items = data.items.slice().sort(function (a, b) {
        if (pending(a) !== pending(b)) return pending(a) ? -1 : 1;
        if (pending(a)) return a.sequence - b.sequence;
        return b.last_activity - a.last_activity || b.sequence - a.sequence;
      });
      document.getElementById('monitorActive').textContent = data.counts.active + ' / ' + data.max_active;
      slots.replaceChildren();
      for (var i = 0; i < data.max_active; i++) {
        slots.appendChild(element('span', null, i < data.counts.active ? 'vm-taken' : ''));
      }
      ['Waiting', 'Inactive', 'Errors', 'Cancelled', 'Success'].forEach(function (name) {
        document.getElementById('monitor' + name).textContent = data.counts[name.toLowerCase()];
      });
      items.forEach(function (item) {
        if (!canStop(item)) {
          stopping.delete(item.id);
          if (awaitingStop === item.id && item.status === 'cancelled') {
            showStopStatus(item, 'Envio interrompido.', 'success');
          }
        }
      });
      if (selectedResume && !verifying && !items.some(function (item) {
        return selectedResume.id === item.id && canResume(item);
      })) hideResume();
      render();
      updated.textContent = 'Atualizado às ' + clock.format(new Date(generatedAt * 1000));
      updated.className = 'vm-online';
      failure.hidden = true;
    } catch (error) {
      if (!stopped) {
        updated.className = 'vm-offline';
        failure.textContent = 'Não foi possível atualizar o painel. Os dados são da última consulta. Tentaremos novamente em instantes. Se a sessão expirou, entre novamente.';
        failure.hidden = false;
        if (!items.length) updated.textContent = 'Aguardando uma consulta bem-sucedida.';
      }
    } finally {
      clearTimeout(timeout);
      busy = false; refresh.disabled = false;
      schedule();
    }
  }
  refresh.addEventListener('click', load);
  if (resumeForm) {
    var closeResume = document.getElementById('monitorResumeClose');
    var submitResume = resumeForm.querySelector('button[type="submit"]');
    closeResume.addEventListener('click', hideResume);
    resumeForm.addEventListener('submit', async function (event) {
      event.preventDefault();
      if (verifying || !selectedResume || stopping.has(selectedResume.id) || !resumeFile.files.length) return;
      verifying = true;
      render();
      resumeFile.disabled = submitResume.disabled = closeResume.disabled = true;
      resumeStatus.textContent = 'Verificando o arquivo original…';
      try {
        var url = root.dataset.resumeUrl.replace('SESSION_ID', encodeURIComponent(selectedResume.id));
        await window.SystemVideoQueue.resume(resumeFile.files[0], url);
        resumeStatus.textContent = 'Retomada incluída na sua fila de vídeos.';
        selectedResume = null;
        resumeFile.value = '';
        load();
      } catch (error) {
        resumeStatus.textContent = error.message;
      } finally {
        verifying = false;
        render();
        resumeFile.disabled = submitResume.disabled = closeResume.disabled = false;
      }
    });
  }
  function applyFilters() {
    page = 0;
    render();
  }
  search.addEventListener('input', applyFilters);
  filter.addEventListener('change', applyFilters);
  metrics.forEach(function (metric) {
    metric.addEventListener('click', function () {
      var state = metric.dataset.monitorFilter;
      filter.value = filter.value === state ? 'all' : state;
      applyFilters();
    });
  });
  clear.addEventListener('click', function () {
    search.value = '';
    filter.value = 'all';
    applyFilters();
    search.focus();
  });
  function changePage(offset) {
    page = Math.max(0, page + offset);
    render();
    document.getElementById('monitorHistory').scrollIntoView({block: 'start'});
  }
  prev.addEventListener('click', function () { changePage(-1); });
  nextPage.addEventListener('click', function () { changePage(1); });
  document.addEventListener('visibilitychange', function () {
    clearTimeout(timer);
    if (!document.hidden) load();
  });
  window.addEventListener('pagehide', function () {
    stopped = true; clearTimeout(timer);
    if (controller) controller.abort();
  });
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) { stopped = false; load(); }
  });
  load();
})();
