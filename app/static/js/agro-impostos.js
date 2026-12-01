(() => {
  const section = document.querySelector('[data-impostos]');
  if (!section) return;
  const form = section.closest('form');
  const amount = form.elements.namedItem(section.dataset.campoBruto);
  const money = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  const taxRows = [...section.querySelectorAll('[data-imposto]')];
  const summary = section.querySelector('[data-imposto-parcelamento]');
  const maxCents = 999_999_999_999; // Numeric(12, 2) dos títulos.

  function cents(value) {
    let text = value.trim().replace(/^R\$\s*/, '');
    if (text === '') return 0;
    if (/^\d+\.\d{1,2}$/.test(text)) text = text.replace('.', ',');
    if (!/^(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]{1,2})?$/.test(text)) return NaN;
    const [integer, fraction = ''] = text.replace(/\./g, '').split(',');
    const amountCents = Number(integer) * 100 + Number(fraction.padEnd(2, '0'));
    return amountCents <= maxCents ? amountCents : NaN;
  }

  function show(name, value) {
    section.querySelector(`[data-imposto-${name}]`).textContent =
      Number.isSafeInteger(value) ? money.format(value / 100) : '—';
  }

  function update() {
    const gross = cents(amount.value);
    let retained = 0;
    for (const row of taxRows) {
      if (!row.querySelector('input[type="checkbox"]').checked) continue;
      const tax = cents(row.querySelector('input[type="text"]').value);
      retained += tax > 0 ? tax : NaN;
    }
    const net = gross >= retained ? gross - retained : NaN;
    show('bruto', gross);
    show('retido', retained);
    show('liquido', net);
    form.dispatchEvent(new CustomEvent('impostos-atualizados', {
      detail: { liquidoCentavos: net },
    }));
    const installments = Number(form.elements.namedItem('quantidade_parcelas')?.value || 1);
    summary.hidden = installments <= 1;
    if (!summary.hidden) {
      summary.textContent = form.elements.namedItem('modo_parcelamento')?.value === 'repetir'
        ? 'O valor bruto e os impostos informados se repetem em cada parcela.'
        : 'O valor bruto e os impostos informados serão divididos entre as parcelas.';
    }
  }

  if (amount) {
    form.addEventListener('input', update);
    form.addEventListener('change', update);
    update();
  }
})();
