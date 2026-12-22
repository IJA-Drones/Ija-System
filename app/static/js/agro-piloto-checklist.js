(() => {
  const form = document.getElementById('agro-weekly-checklist');
  if (!form) return;

  const { saved, draft } = JSON.parse(document.getElementById('agro-checklist-data').textContent);
  const canSave = form.dataset.canSave === 'true';
  const sections = [...form.querySelectorAll('[data-checklist-section]')];
  const submit = form.querySelector('[type="submit"]');

  function syncSubmit() {
    if (submit) submit.disabled = !sections.some(section => section.querySelector('select')?.value);
  }

  function updateObservation(group) {
    const defective = [...group.querySelectorAll('input[type="radio"][value="0"]:checked')]
      .some(input => !input.closest('[data-tank-row][hidden]'));
    const container = group.querySelector('[data-inspection-observation]');
    const input = container.querySelector('textarea');
    container.hidden = !defective;
    input.disabled = !canSave || !defective;
    input.required = canSave && defective;
  }

  function setupImages(section) {
    const panel = section.querySelector('[data-checklist-images]');
    const gallery = panel.querySelector('[data-gallery]');
    const template = panel.querySelector('template');
    const picker = panel.querySelector('[type="file"]');
    const error = panel.querySelector('[role="alert"]');
    const counter = panel.querySelector('[data-photo-count]');
    const limit = Number(picker?.dataset.maxImages);
    const drafts = new Map();
    let photos = [];

    function validate() {
      const count = photos.filter(photo => !photo.removed).length;
      counter.textContent = `${count} de ${limit} fotos`;
      const problem = count > limit ? `Mantenha no máximo ${limit} fotos por equipamento.`
        : photos.find(photo => photo.error)?.error || '';
      picker.setCustomValidity(problem);
      error.textContent = problem;
    }

    function syncFiles() {
      const transfer = new DataTransfer();
      for (const photo of photos) {
        if (photo.file) transfer.items.add(photo.file);
      }
      picker.files = transfer.files;
      validate();
    }

    function addPreview(photo, index) {
      const item = template.content.firstElementChild.cloneNode(true);
      const image = item.querySelector('img');
      const button = item.querySelector('button');
      const checkbox = item.querySelector('input');
      if (photo.file) {
        item.querySelector('label').remove();
        image.alt = `Prévia de ${photo.file.name}`;
        image.onload = () => {
          if (image.naturalWidth * image.naturalHeight > Number(picker.dataset.maxMp) * 1e6) {
            photo.error = `Descarte ${photo.file.name} e use uma foto de até ${picker.dataset.maxMp} megapixels.`;
            validate();
          }
        };
        image.onerror = () => {
          photo.error = `Não foi possível abrir ${photo.file.name}. Descarte a foto e tente novamente.`;
          validate();
        };
        button.setAttribute('aria-label', `Descartar ${photo.file.name}`);
        button.addEventListener('click', () => {
          URL.revokeObjectURL(photo.url);
          photos.splice(photos.indexOf(photo), 1);
          item.remove();
          syncFiles();
          picker.focus();
        });
      } else {
        image.alt = `Abrir foto salva ${index + 1} em nova aba`;
        image.loading = 'lazy';
        item.querySelector('a').href = photo.url;
        button?.remove();
        if (checkbox) {
          checkbox.value = photo.id;
          checkbox.checked = photo.removed;
          checkbox.setAttribute('aria-label', `Remover foto ${index + 1} ao salvar`);
          checkbox.addEventListener('change', () => {
            photo.removed = checkbox.checked;
            image.classList.toggle('opacity-50', photo.removed);
            validate();
          });
          image.classList.toggle('opacity-50', checkbox.checked);
        }
      }
      image.src = photo.url;
      gallery.append(item);
    }

    picker?.addEventListener('change', () => {
      const files = [...picker.files];
      const total = photos.filter(photo => !photo.removed).length + files.length;
      let problem = '';
      if (total > limit) {
        problem = `O limite é de ${limit} fotos por equipamento.`;
      } else if (files.some(file => file.size > Number(picker.dataset.maxMb) * 1024 * 1024)) {
        problem = `Cada foto deve ter até ${picker.dataset.maxMb} MB.`;
      } else if (files.some(file => file.type && !picker.accept.split(',').includes(file.type))) {
        problem = 'Use JPG, PNG ou WebP.';
      } else {
        for (const file of files) {
          const photo = { file, url: URL.createObjectURL(file) };
          photos.push(photo);
          addPreview(photo);
        }
      }
      syncFiles();
      if (problem) error.textContent = `Seleção não adicionada. ${problem}`;
    });

    return id => {
      if (!drafts.has(id)) drafts.set(id, (saved[id]?.images ?? []).map(photo => ({ ...photo })));
      photos = drafts.get(id);
      gallery.replaceChildren();
      panel.hidden = !canSave && !photos.length;
      photos.forEach(addPreview);
      if (picker) syncFiles();
    };
  }

  for (const section of sections) {
    const select = section.querySelector('select');
    if (!select) continue;
    const fields = section.querySelector('[data-checklist-fields]');
    const groups = [...fields.querySelectorAll('[data-inspection-group]')];
    const inputs = [...fields.querySelectorAll('input:not([type="file"]), textarea')];
    const showImages = setupImages(section);
    const tank = section.querySelector('[data-tank-row]');
    const status = section.querySelector('[data-saved-status]');
    const drafts = new Map();
    let activeId = select.value;

    const posted = draft?.[section.dataset.checklistSection];
    if (posted?.id) drafts.set(posted.id, posted.fields);

    function showSelection() {
      const record = saved[activeId];
      const values = drafts.get(activeId) ?? record?.fields ?? {};
      fields.hidden = !activeId;
      fields.disabled = !activeId || !canSave;
      status.textContent = record ? `Salvo nesta semana em ${record.savedAt} por ${record.responsible}.` : '';

      for (const input of inputs) {
        const value = values[input.name];
        if (input.type === 'radio') {
          input.checked = value === input.value || value === (input.value === '1');
        } else {
          input.value = value ?? '';
        }
      }
      if (tank) {
        tank.hidden = select.selectedOptions[0]?.dataset.hasTank !== 'true';
        for (const radio of tank.querySelectorAll('input')) radio.disabled = tank.hidden;
        section.querySelector('[data-structure-title]').textContent = tank.hidden
          ? 'Trem de pouso e câmeras' : 'Tanque, trem de pouso e câmeras';
      }
      groups.forEach(updateObservation);
      showImages(activeId);
      syncSubmit();
    }

    select.addEventListener('change', () => {
      if (activeId && canSave) {
        drafts.set(activeId, Object.fromEntries(inputs
          .filter(input => input.type !== 'radio' || input.checked)
          .map(input => [input.name, input.value])));
      }
      activeId = select.value;
      showSelection();
    });
    fields.addEventListener('change', event => {
      if (event.target.type === 'radio') updateObservation(event.target.closest('[data-inspection-group]'));
    });
    showSelection();
  }

  if (!canSave) return;
  const canvas = form.querySelector('#signature-pad');
  const context = canvas.getContext('2d');
  const input = form.elements.assinatura_piloto;
  const error = form.querySelector('[data-signature-error]');
  let pointer = null;
  let drew = false;

  context.strokeStyle = '#1a365d';
  context.lineWidth = 3;
  context.lineCap = 'round';
  context.lineJoin = 'round';

  if (input.value) {
    const previous = new Image();
    const value = input.value;
    previous.onload = () => {
      if (input.value === value && pointer === null) context.drawImage(previous, 0, 0);
    };
    previous.src = value;
  }

  function point(event) {
    const rect = canvas.getBoundingClientRect();
    return [(event.clientX - rect.left) * canvas.width / rect.width,
      (event.clientY - rect.top) * canvas.height / rect.height];
  }

  canvas.addEventListener('pointerdown', event => {
    if (pointer !== null || event.button !== 0) return;
    pointer = event.pointerId;
    drew = false;
    canvas.setPointerCapture(pointer);
    context.beginPath();
    context.moveTo(...point(event));
  });
  canvas.addEventListener('pointermove', event => {
    if (pointer !== event.pointerId) return;
    context.lineTo(...point(event));
    context.stroke();
    drew = true;
  });
  for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    canvas.addEventListener(type, event => {
      if (pointer !== event.pointerId) return;
      pointer = null;
      if (drew) {
        input.value = canvas.toDataURL('image/png');
        error.hidden = true;
      }
    });
  }
  form.querySelector('[data-clear-signature]').addEventListener('click', () => {
    context.clearRect(0, 0, canvas.width, canvas.height);
    input.value = '';
    error.hidden = true;
  });
  form.addEventListener('submit', event => {
    if (!input.value) {
      event.preventDefault();
      // A assinatura pendente não deve ativar o bloqueio de envio do formulário em base.html.
      event.stopImmediatePropagation();
      error.hidden = false;
      error.scrollIntoView({ block: 'nearest' });
    }
  });
})();
