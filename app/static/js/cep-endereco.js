// Compartilhado pelo cadastro de solicitações e pela consulta de geolocalização.
window.initCepPorEndereco = function ({ url, logradouro, onFound }) {
  const button = document.getElementById('btnBuscarCepEndereco');
  const cep = document.getElementById('cep');
  const feedback = document.getElementById('cep-endereco-status');
  const fields = {
    logradouro,
    bairro: document.getElementById('bairro'),
    cidade: document.getElementById('cidade'),
    uf: document.getElementById('uf'),
  };
  const unavailable = 'Consulta de CEP indisponível. Tente novamente em instantes ou informe o CEP manualmente.';

  function message(text, error = false) {
    feedback.textContent = text;
    feedback.classList.toggle('text-danger', error);
  }

  function address() {
    return Object.fromEntries(Object.entries(fields).map(([key, field]) =>
      [key, field.value.trim().replace(/\s+/g, ' ')]
    ));
  }

  for (const input of [cep, ...Object.values(fields)]) {
    input.addEventListener('input', () => message(''));
  }

  button.addEventListener('click', async () => {
    if (button.disabled) return;
    const payload = address();
    if (payload.logradouro.length < 3 || payload.cidade.length < 3 ||
        !payload.bairro || !/^[a-z]{2}$/i.test(payload.uf)) {
      message('Informe ao menos 3 caracteres no logradouro e na cidade, o bairro e a UF com 2 letras.', true);
      return;
    }

    const initialCep = cep.value;
    const changed = () => {
      const current = address();
      return cep.value !== initialCep || Object.keys(payload).some(key => current[key] !== payload[key]);
    };
    const label = button.innerHTML;
    button.disabled = true;
    button.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Buscando';
    message('');
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
        signal: window.AbortSignal?.timeout?.(12000),
      });
      const data = await response.json().catch(() => null);
      if (changed()) return;
      if (response.redirected || response.status === 401 || response.status === 403) {
        message('Não foi possível autorizar a consulta. Confira sua sessão e tente novamente.', true);
        return;
      }
      if (response.ok && data?.matches === 0) {
        message(data.error || 'Nenhum CEP encontrado. Confira o endereço ou informe o CEP manualmente.');
        return;
      }
      if (!response.ok || !data?.ok || !/^\d{5}-?\d{3}$/.test(data.cep)) {
        message(data?.error || unavailable, true);
        return;
      }

      cep.value = String(data.cep).replace(/^(\d{5})-?(\d{3})$/, '$1-$2');
      message(data.matches > 1 ? 'Há mais de um resultado. Confira o CEP sugerido.' : 'CEP encontrado.');
      onFound?.(data);
    } catch {
      if (!changed()) message(unavailable, true);
    } finally {
      button.disabled = false;
      button.innerHTML = label;
    }
  });
};
