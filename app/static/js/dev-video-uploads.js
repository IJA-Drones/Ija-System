(function () {
  'use strict';
  var root = document.getElementById('videoUploadMonitor');
  if (!root) return;
  var rows = document.getElementById('monitorRows');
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
    waiting: ['Na fila', 'bg-secondary'], active: ['Recebendo vídeo', 'bg-primary'],
    processing: ['Processando / Skybox', 'bg-primary'], inactive: ['Sem atualização', 'bg-warning text-dark'],
    stalled: ['Sem partes novas', 'bg-warning text-dark'],
    cancelling: ['Interrompendo', 'bg-info text-dark'], cancelled: ['Interrompido', 'bg-secondary'],
    success: ['Concluído', 'bg-success'], error: ['Com erro', 'bg-danger']
  };
  var dates = new Intl.DateTimeFormat('pt-BR', {
    timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit'
  });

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
  function matches(item) {
    var term = search.value.trim().toLocaleLowerCase('pt-BR');
    var text = [item.sender_name, item.sender_pilot, item.os_pilot, item.os_id,
      item.team_name, item.municipality, item.file_name].join(' ').toLocaleLowerCase('pt-BR');
    var state = filter.value;
    return (!term || text.indexOf(term) !== -1) && (state === 'all' ||
      (state === 'ongoing' ? ['active', 'processing', 'stalled', 'cancelling'].includes(item.status) : item.status === state));
  }
  function canStop(item) {
    return ['waiting', 'active', 'processing'].includes(item.queue_state) &&
      ['waiting', 'active', 'processing', 'inactive', 'stalled'].includes(item.status);
  }
  function showStopStatus(item, message, style) {
    awaitingStop = style === 'info' ? item.id : null;
    stopStatus.textContent = 'OS ' + item.os_id + ' · ' + message;
    stopStatus.className = 'alert alert-' + style + ' mt-3 mb-0';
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
  function render() {
    var fragment = document.createDocumentFragment();
    var visible = items.filter(matches);
    visible.forEach(function (item) {
      var row = element('tr');
      var sender = element('td', item.sender_pilot || item.sender_name);
      if (item.sender_pilot) detail(sender, 'Conta: ' + item.sender_name);
      if (item.os_pilot && item.os_pilot !== item.sender_pilot) detail(sender, 'Piloto da OS: ' + item.os_pilot);
      row.appendChild(sender);
      var order = element('td');
      order.appendChild(element('strong', 'OS ' + item.os_id));
      detail(order, item.team_name);
      detail(order, item.municipality);
      row.appendChild(order);
      var file = element('td', item.file_name || 'Nome indisponível');
      detail(file, bytes(item.total_bytes || null));
      row.appendChild(file);
      var status = element('td');
      var label = labels[item.status] || ['Situação indisponível', 'bg-secondary'];
      status.appendChild(element('span', label[0], 'badge ' + label[1]));
      if (item.queue_position) detail(status, 'Posição ' + item.queue_position + ' da fila');
      detail(status, item.message);
      detail(status, item.error, 'monitor-error');
      detail(status, item.notice, 'monitor-notice');
      if (resumeForm && !stopping.has(item.id) && item.status === 'inactive' && ['active', 'waiting'].includes(item.queue_state)
          && Number.isFinite(item.received_bytes)) {
        var resume = element('button', 'Retomar com o arquivo original', 'btn btn-outline-primary btn-sm mt-2');
        resume.type = 'button';
        resume.addEventListener('click', function () {
          if (verifying || stopping.has(item.id)) return;
          selectedResume = item;
          resumeForm.hidden = false;
          resumeFile.value = '';
          document.getElementById('monitorResumeTitle').textContent = 'Selecione o original da OS ' + item.os_id;
          resumeStatus.textContent = item.received_bytes
            ? 'O arquivo será comparado com as partes gravadas.'
            : 'Este envio ainda está em 0 MB. Selecione o arquivo original para enviar o vídeo inteiro.';
          resumeFile.focus();
        });
        status.appendChild(resume);
      }
      if (canStop(item)) {
        var stop = element('button', stopping.has(item.id) ? 'Interrompendo…' : 'Interromper envio',
          'btn btn-outline-danger btn-sm d-block mt-2');
        stop.type = 'button';
        stop.disabled = stopping.has(item.id) || (verifying && selectedResume?.id === item.id);
        stop.setAttribute('aria-label', (stopping.has(item.id) ? 'Interrompendo' : 'Interromper') + ' envio da OS ' + item.os_id);
        stop.addEventListener('click', function () { return stopUpload(item); });
        status.appendChild(stop);
      }
      row.appendChild(status);
      var progress = element('td', undefined, 'monitor-progress');
      progress.appendChild(element('span', item.progress_label));
      if (item.progress !== null && Number.isFinite(item.progress)) {
        var percentage = Math.max(0, Math.min(100, item.progress));
        detail(progress, percentage.toLocaleString('pt-BR', {maximumFractionDigits: 1}) + '%');
        var track = element('div', undefined, 'progress');
        track.setAttribute('role', 'progressbar');
        track.setAttribute('aria-label', 'OS ' + item.os_id + ': ' + item.progress_label);
        track.setAttribute('aria-valuemin', '0'); track.setAttribute('aria-valuemax', '100');
        track.setAttribute('aria-valuenow', String(percentage));
        var bar = element('div', undefined, 'progress-bar' + (item.status === 'error' ? ' bg-danger' : ''));
        if (item.status === 'cancelled') bar.className += ' bg-secondary';
        bar.style.width = percentage + '%';
        track.appendChild(bar); progress.appendChild(track);
      } else detail(progress, 'Progresso indisponível');
      if (item.received_bytes !== null && item.total_bytes) {
        detail(progress, bytes(item.received_bytes) + ' de ' + bytes(item.total_bytes) + ' recebidos');
      }
      row.appendChild(progress);
      var startDate = new Date(item.started_at * 1000);
      var hasStart = Number.isFinite(item.started_at) && item.started_at > 0 && Number.isFinite(startDate.getTime());
      var start = element('td', hasStart ? dates.format(startDate) : '—');
      detail(start, hasStart ? item.start_label : 'Horário não registrado');
      row.appendChild(start);
      var elapsed = element('td');
      if (Number.isFinite(item.duration_seconds)) {
        elapsed.appendChild(element('strong', duration(item.duration_seconds)));
        var elapsedLabel = 'Tempo decorrido';
        if (item.status === 'success') elapsedLabel = item.duration_scope === 'queue' ? 'Tempo total' : 'Total do processamento';
        else if (item.status === 'error') elapsedLabel = 'Até o último registro';
        else if (item.status === 'cancelled') elapsedLabel = 'Até a interrupção';
        else if (item.status === 'inactive') elapsedLabel = 'Até a última atividade';
        detail(elapsed, elapsedLabel);
        detail(elapsed, item.duration_scope === 'queue' ? 'Inclui espera na fila' : 'Desde o processamento');
      } else {
        elapsed.appendChild(element('span', '—'));
        detail(elapsed, 'Duração indisponível');
      }
      row.appendChild(elapsed);
      var activity = element('td', dates.format(new Date(item.last_activity * 1000)));
      detail(activity, 'Último sinal · horário de Brasília');
      if (Number.isFinite(item.last_part_at) && item.last_part_at > 0) {
        detail(activity, 'Última parte confirmada em ' + dates.format(new Date(item.last_part_at * 1000)));
      }
      row.appendChild(activity);
      fragment.appendChild(row);
    });
    rows.replaceChildren(fragment);
    empty.hidden = visible.length > 0;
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
      if (!Array.isArray(data.items) || !data.counts) throw new Error('monitor_invalid');
      if (stopped) return;
      items = data.items.slice().sort(function (a, b) {
        var aPending = ['waiting', 'active', 'processing', 'cancelling'].includes(a.queue_state);
        var bPending = ['waiting', 'active', 'processing', 'cancelling'].includes(b.queue_state);
        if (aPending !== bPending) return aPending ? -1 : 1;
        if (aPending) return a.sequence - b.sequence;
        return b.last_activity - a.last_activity || b.sequence - a.sequence;
      });
      document.getElementById('monitorActive').textContent = data.counts.active + ' / ' + data.max_active;
      ['Waiting', 'Inactive', 'Errors', 'Cancelled', 'Success'].forEach(function (name) {
        document.getElementById('monitor' + name).textContent = data.counts[name.toLowerCase()];
      });
      items.forEach(function (item) {
        if (!canStop(item)) {
          stopping.delete(item.id);
          if (!verifying && selectedResume?.id === item.id) hideResume();
          if (awaitingStop === item.id && item.status === 'cancelled') {
            showStopStatus(item, 'Envio interrompido.', 'success');
          }
        }
      });
      render();
      updated.textContent = 'Atualizado em ' + dates.format(new Date(data.generated_at * 1000)) + ' · Horário de Brasília';
      failure.hidden = true;
    } catch (error) {
      if (!stopped) {
        failure.textContent = 'Não foi possível atualizar o painel. Os dados exibidos são da última consulta. Tentaremos novamente automaticamente; se a sessão expirou, entre no Sistema novamente.';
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
  search.addEventListener('input', render);
  filter.addEventListener('change', render);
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
