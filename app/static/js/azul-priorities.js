(() => {
  const button = document.querySelector('[data-azp-copy]');
  if (!button) return;
  const summary = button.closest('.azp-briefing').querySelector('.azp-text');
  const label = Array.from(button.childNodes);
  let reset;

  button.addEventListener('click', async () => {
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(summary.value);
      button.textContent = 'Resumo copiado';
      summary.hidden = true;
    } catch {
      summary.hidden = false;
      summary.focus();
      summary.select();
      button.textContent = 'Copie o texto abaixo';
    }
    reset = setTimeout(() => button.replaceChildren(...label), 3000);
  });
})();
