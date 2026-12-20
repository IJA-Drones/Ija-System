(() => {
  const banco = document.getElementById('banco_agro_id');
  const campoMotivo = document.getElementById('motivo_caixinha_campo');
  const motivo = document.getElementById('motivo_caixinha');

  function atualizarMotivo() {
    const caixinha = banco.value === 'caixinha';
    campoMotivo.hidden = !caixinha;
    motivo.required = caixinha;
    motivo.disabled = !caixinha;
  }

  banco.addEventListener('change', atualizarMotivo);
  window.addEventListener('pageshow', atualizarMotivo);
  atualizarMotivo();
})();
