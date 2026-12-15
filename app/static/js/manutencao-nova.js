(() => {
  'use strict';

  const form = document.getElementById('os-opening-form');
  if (!form) return;

  const equipmentSelect = form.querySelector('#equipamento_id');
  const card = form.querySelector('[data-os-open-equipment]');
  const photo = card.querySelector('[data-os-equipment-photo]');
  const icon = card.querySelector('[data-os-equipment-icon]');
  const notesSection = form.querySelector('[data-os-control-notes]');
  const notes = form.elements.observacoes_controle;
  const originalNotes = form.elements.observacoes_controle_originais;

  function updateNotesCount() {
    notesSection.querySelector('[data-notes-count]').textContent = `${notes.value.length}/${notes.maxLength}`;
  }

  function showEquipment(resetNotes) {
    const option = equipmentSelect.selectedOptions[0];
    const storedNotes = option?.dataset.controlNotes;
    const isControl = storedNotes !== undefined;
    notesSection.hidden = notes.disabled = originalNotes.disabled = !isControl;
    if (resetNotes) notes.value = originalNotes.value = storedNotes ?? '';
    updateNotesCount();
    card.hidden = !option?.value;
    if (card.hidden) return;

    card.querySelectorAll('[data-os-equipment-field]').forEach(field => {
      field.textContent = option.dataset[field.dataset.osEquipmentField];
    });
    const isVehicle = option.dataset.vehicle === 'true';
    const title = isControl ? 'Dados do controle remoto' : (isVehicle ? 'Dados do veículo' : 'Dados do drone');
    card.querySelector('#os-selected-title').textContent = title;
    card.querySelector('[data-os-serial-label]').textContent = isVehicle ? 'Placa' : 'Nº de série';
    icon.querySelector('i').className = isControl ? 'bi bi-controller' : (isVehicle ? 'bi bi-truck' : 'bi bi-airplane-engines');
    const photoUrl = option.dataset.photo;
    photo.hidden = !photoUrl;
    icon.hidden = Boolean(photoUrl);
    if (photoUrl) {
      photo.src = photoUrl;
      photo.alt = `Imagem do modelo ${option.dataset.model}`;
    }
  }

  form.querySelector('[data-change-equipment]')?.addEventListener('click', () => {
    equipmentSelect.focus();
    if (typeof equipmentSelect.showPicker === 'function') equipmentSelect.showPicker();
  });
  notes.addEventListener('input', updateNotesCount);
  equipmentSelect.addEventListener('change', () => showEquipment(true));
  showEquipment(false);
})();
