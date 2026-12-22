export function setupImages(panel) {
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

  return (images = [], id = null) => {
    if (!drafts.has(id)) drafts.set(id, images.map(photo => ({ ...photo })));
    photos = drafts.get(id);
    gallery.replaceChildren();
    panel.hidden = !picker && !photos.length;
    photos.forEach(addPreview);
    if (picker) syncFiles();
  };
}

for (const panel of document.querySelectorAll('[data-checklist-images][data-saved-images]')) {
  const showImages = setupImages(panel);
  showImages(JSON.parse(panel.dataset.savedImages));
}
