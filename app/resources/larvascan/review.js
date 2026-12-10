const labels = {
  agua_visivel: ['Água visível', '#57d7ff'],
  possivel_acumulo: ['Possível acúmulo', '#fed15c'],
  larva: ['Larva', '#b9ff72'],
};
const maxEncodedJpeg = 4 * Math.ceil((2 * 1024 ** 2) / 3);

export function bindTrainingReview({ url, group: defaultGroup, getFrame, onError }) {
  const element = id => document.getElementById(`larvascan-review${id ? '-' + id : ''}`);
  const dialog = element('dialog');
  const canvas = element('canvas');
  const context = canvas.getContext('2d');
  const frame = document.createElement('canvas');
  const confirm = element('approved');
  const group = element('group');
  const assessable = element('visible');
  const select = element('class');
  const zoom = element('zoom');
  const clear = element('clear');
  const status = element('status');
  const save = element('save');
  const close = element('close');
  const list = element('boxes');
  let selection;
  let boxes = [];
  let drawing = null;
  let saving = false;

  function render() {
    context.drawImage(frame, 0, 0, canvas.width, canvas.height);
    for (const box of drawing ? [...boxes, toBox(drawing)] : boxes) {
      const [x, y, w, h] = box.caixa;
      const rect = [x * canvas.width, y * canvas.height, w * canvas.width, h * canvas.height];
      context.lineWidth = 3;
      context.strokeStyle = '#17212c';
      context.strokeRect(...rect);
      context.lineWidth = 1.5;
      context.strokeStyle = labels[box.classe][1];
      context.strokeRect(...rect);
    }
  }

  function renderList() {
    list.replaceChildren(...boxes.map((box, index) => {
      const row = document.createElement('li');
      const remove = document.createElement('button');
      const label = labels[box.classe][0];
      remove.type = 'button';
      remove.className = 'btn btn-sm btn-outline-secondary';
      remove.textContent = `${label} ×`;
      remove.setAttribute('aria-label', `Remover caixa ${index + 1} de ${label}`);
      remove.addEventListener('click', () => {
        if (saving) return;
        boxes.splice(index, 1);
        changed();
      });
      row.append(remove);
      return row;
    }));
    render();
  }

  function changed() {
    confirm.checked = false;
    status.textContent = '';
    renderList();
  }

  function position(event) {
    const rect = canvas.getBoundingClientRect();
    const x = Math.round(Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)) * frame.width) / frame.width;
    const y = Math.round(Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)) * frame.height) / frame.height;
    return [x, y];
  }

  function toBox({ start, end, classe }) {
    const [x, y] = start;
    const [nextX, nextY] = end;
    return { classe, caixa: [Math.min(x, nextX), Math.min(y, nextY), Math.abs(nextX - x), Math.abs(nextY - y)] };
  }

  canvas.addEventListener('pointerdown', event => {
    if (saving || drawing || boxes.length >= 250 || event.button !== 0) return;
    if (select.value === 'larva' && !assessable.checked) {
      status.textContent = 'Indique que há detalhe suficiente para avaliar larvas.';
      assessable.focus();
      return;
    }
    const point = position(event);
    drawing = { pointer: event.pointerId, classe: select.value, start: point, end: point };
    canvas.setPointerCapture(event.pointerId);
    render();
  });
  canvas.addEventListener('pointermove', event => {
    if (drawing?.pointer !== event.pointerId) return;
    drawing.end = position(event);
    render();
  });
  canvas.addEventListener('pointerup', event => {
    if (drawing?.pointer !== event.pointerId) return;
    drawing.end = position(event);
    const box = toBox(drawing);
    drawing = null;
    if (Math.round(box.caixa[2] * frame.width) >= 2 && Math.round(box.caixa[3] * frame.height) >= 2) {
      boxes.push(box);
      changed();
    } else render();
  });
  canvas.addEventListener('pointercancel', () => { drawing = null; render(); });
  clear.addEventListener('click', () => {
    if (saving) return;
    boxes = [];
    changed();
  });
  assessable.addEventListener('change', () => { confirm.checked = false; status.textContent = ''; });
  zoom.addEventListener('change', () => { canvas.style.width = `${Number(zoom.value) * 100}%`; });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
  dialog.addEventListener('close', () => {
    dialog.hidden = true;
    drawing = null;
    frame.width = frame.height = 1;
  });

  element().addEventListener('click', () => {
    const details = getFrame();
    if (!details) {
      onError('Aguarde o quadro carregar para abrir a revisão.');
      return;
    }
    const { media, width, height, proposals, ...metadata } = details;
    const scale = Math.min(1, 4096 / Math.max(width, height));
    frame.width = Math.max(1, Math.round(width * scale));
    frame.height = Math.max(1, Math.round(height * scale));
    try {
      frame.getContext('2d').drawImage(media, 0, 0, frame.width, frame.height);
    } catch {
      onError('Não foi possível capturar o quadro desta mídia.');
      return;
    }
    selection = { ...metadata, id: crypto.randomUUID() };
    canvas.width = Math.min(1700, frame.width);
    canvas.height = Math.max(1, Math.round(frame.height * canvas.width / frame.width));
    boxes = proposals.filter(({ caixa: [x, y, w, h] }) =>
      x >= 0 && y >= 0 && x + w <= 1.000001 && y + h <= 1.000001 &&
      Math.round(w * frame.width) >= 2 && Math.round(h * frame.height) >= 2
    ).map(({ classe, caixa }) => ({ classe, caixa }));
    if (!group.value) group.value = defaultGroup;
    status.textContent = '';
    save.disabled = false;
    confirm.checked = assessable.checked = false;
    select.value = 'agua_visivel';
    zoom.value = '1';
    canvas.style.width = '';
    renderList();
    dialog.hidden = false;
    dialog.showModal();
  });

  element('form').addEventListener('submit', async event => {
    event.preventDefault();
    if (saving || !confirm.checked) return;
    if (!assessable.checked && boxes.some(box => box.classe === 'larva')) {
      status.textContent = 'Indique se há detalhe para avaliar larvas ou remova suas caixas.';
      return;
    }
    saving = true;
    save.disabled = close.disabled = true;
    group.readOnly = assessable.disabled = confirm.disabled = true;
    status.textContent = 'Salvando exemplo…';
    try {
      let jpeg;
      for (const quality of [.88, .74, .60]) {
        jpeg = frame.toDataURL('image/jpeg', quality).split(',')[1];
        if (jpeg && jpeg.length <= maxEncodedJpeg) break;
      }
      if (!jpeg || jpeg.length > maxEncodedJpeg) throw Error('O quadro é grande demais para salvar.');
      const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
      const response = await fetch(url, {
        method: 'POST',
        signal: globalThis.AbortSignal?.timeout?.(30_000),
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, Accept: 'application/json' },
        body: JSON.stringify({ ...selection, grupo: group.value.trim(), caixas: boxes,
          revisado: true, larvas_avaliaveis: assessable.checked, jpeg }),
      });
      if (response.status === 409) throw Error('A mídia ou esta revisão mudou. Reabra a revisão.');
      if (!response.ok) throw Error('Não foi possível salvar o exemplo. Confira as caixas e tente novamente.');
      status.textContent = 'Exemplo salvo para a próxima rodada de treino.';
      confirm.checked = false;
    } catch (error) {
      status.textContent = error.message;
      save.disabled = false;
    } finally {
      saving = false;
      close.disabled = group.readOnly = assessable.disabled = confirm.disabled = false;
    }
  });
}
