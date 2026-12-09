(() => {
  'use strict';

  const fileInput = document.getElementById('imagens');
  if (fileInput) {
    const preview = document.getElementById('anexos-previa');
    const error = document.getElementById('anexos-erro');
    const allowed = ['image/png', 'image/jpeg', 'image/webp'];
    const maxSize = 5 * 1024 * 1024;
    let previewUrls = [];

    function clearPreview() {
      preview.replaceChildren();
      previewUrls.forEach(url => URL.revokeObjectURL(url));
      previewUrls = [];
    }

    fileInput.addEventListener('change', () => {
      clearPreview();
      const files = Array.from(fileInput.files);
      let problem = '';
      if (files.length > 2) {
        problem = 'Escolha no máximo duas imagens.';
      } else if (files.some(file => file.size > maxSize)) {
        problem = 'Cada imagem pode ter até 5 MB.';
      } else if (files.some(file => file.type && !allowed.includes(file.type))) {
        problem = 'Use uma imagem em JPG, PNG ou WebP.';
      }
      fileInput.setCustomValidity(problem);
      fileInput.setAttribute('aria-invalid', String(Boolean(problem)));
      error.textContent = problem;
      if (problem) return;
      for (const file of files) {
        const url = URL.createObjectURL(file);
        const img = new Image();
        img.src = url;
        img.alt = 'Prévia de ' + file.name;
        previewUrls.push(url);
        preview.append(img);
      }
    });

    const form = fileInput.form;
    const impact = form.querySelector('[data-sup-impacto]');
    function updateImpact() {
      const show = form.elements.categoria.value === 'erro';
      impact.hidden = !show;
      form.elements.impacto.disabled = !show;
    }
    for (const choice of form.querySelectorAll('[name="categoria"]')) {
      choice.addEventListener('change', updateImpact);
    }
    updateImpact();
  }

  const triage = document.querySelector('[data-sup-triagem]');
  if (triage) {
    const fields = triage.elements;
    const current = triage.dataset.statusAtual;
    const initialDays = triage.dataset.diasAtuais;
    const summaryLabel = triage.querySelector('[data-sup-resumo]');
    function syncTriage() {
      const category = fields.categoria.value;
      for (const option of fields.status.options) {
        const unavailable = (option.value === 'planejada' && category !== 'sugestao') ||
          (option.value === 'duplicado' && category !== 'erro');
        option.disabled = unavailable;
        option.hidden = unavailable;
      }
      if (fields.status.selectedOptions[0]?.disabled) {
        fields.status.value = current === 'planejada' && category !== 'sugestao' ? 'em_analise' : current;
      }
      const status = fields.status.value;
      const changing = status !== current;
      const ask = status === 'aguardando_solicitante' && changing;
      const close = status === 'concluido' && changing;
      const duplicate = status === 'duplicado';
      fields.responsavel_id.required = status !== 'em_analise';
      fields.estimativa_dias.required = status === 'em_andamento';
      fields.resumo.required = ask || close;
      summaryLabel.textContent = ask ? 'Pergunta para o solicitante' : close ? 'Resumo da conclusão' : 'Atualização para o solicitante';
      triage.querySelector('[data-sup-field="duplicado"]').hidden = !duplicate;
      fields.duplicado_de_id.disabled = !duplicate;
      fields.duplicado_de_id.required = duplicate;
      // Um dev também pode renovar o mesmo número de dias a partir de hoje.
      triage.querySelector('[data-sup-field="justificativa"]').hidden = !initialDays;
      fields.justificativa.disabled = !initialDays;
      fields.justificativa.required = Boolean(initialDays && fields.estimativa_dias.value &&
        Number(initialDays) !== Number(fields.estimativa_dias.value));
    }
    fields.status.addEventListener('change', syncTriage);
    fields.categoria.addEventListener('change', syncTriage);
    fields.estimativa_dias.addEventListener('input', syncTriage);
    syncTriage();
  }
})();
