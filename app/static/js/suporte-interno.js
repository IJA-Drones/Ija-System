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
    const card = triage.querySelector('[data-sup-field="card"]');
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
      if (card) {
        card.hidden = card.disabled = !close;
        for (const choice of card.querySelectorAll('input[type="radio"]')) {
          choice.required = close;
          if (!close) choice.checked = false;
        }
      }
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

  const azul = document.querySelector('[data-sup-azul]');
  if (azul) {
    const form = azul.querySelector('form');
    const submit = form.querySelector('button[type="submit"]');
    const status = azul.querySelector('[data-sup-azul-status]');
    const result = azul.querySelector('[data-sup-azul-resultado]');
    const notice = azul.querySelector('[data-sup-azul-aviso]');
    const coverage = azul.querySelector('[data-sup-azul-cobertura]');
    const prompt = azul.querySelector('#azul-prompt');
    const copyStatus = azul.querySelector('[data-sup-azul-copia-status]');
    const headings = {
      resumo: azul.querySelector('[data-sup-azul-resumo]'),
      pontos: azul.querySelector('[data-sup-azul-pontos]'),
      roteiro: azul.querySelector('[data-sup-azul-roteiro]'),
    };

    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      status.textContent = 'Reunindo as informações do chamado…';
      copyStatus.textContent = '';
      result.hidden = true;
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          headers: { Accept: 'application/json' },
          body: new URLSearchParams(new FormData(form)),
          redirect: 'error',
        });
        if (!response.ok) throw new Error('Análise indisponível');
        const data = await response.json();
        for (const [key, element] of Object.entries(headings)) {
          element.textContent = data[key];
        }
        notice.textContent = data.aviso || '';
        notice.hidden = !data.aviso;
        const details = [];
        if (data.imagens_anexadas) {
          details.push(`Imagens anexadas usadas na análise (${data.imagens_analisadas}/${data.imagens_anexadas}).`);
        }
        if (data.historico_parcial) {
          details.push('O resumo usa as atualizações mais recentes do histórico selecionado.');
        }
        coverage.textContent = details.join(' ');
        coverage.hidden = !details.length;
        prompt.value = data.prompt;
        result.hidden = false;
        status.textContent = data.modo === 'ia' ? 'Análise concluída.' : 'Resumo local pronto.';
      } catch (_) {
        status.textContent = 'Não foi possível carregar a análise. Confira sua sessão ou tente novamente.';
      } finally {
        submit.disabled = false;
      }
    });

    azul.querySelector('[data-sup-azul-copiar]').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(prompt.value);
        copyStatus.textContent = 'Prompt copiado.';
      } catch (_) {
        prompt.focus();
        prompt.select();
        copyStatus.textContent = 'Texto selecionado. Use o comando de copiar do seu dispositivo.';
      }
    });
  }

  const selecaoSprint = document.querySelector('[data-sup-selecao-sprint]');
  if (selecaoSprint) {
    const busca = selecaoSprint.querySelector('[data-sup-sprint-busca]');
    const campo = busca.querySelector('input');
    const vazio = selecaoSprint.querySelector('[data-sup-sprint-busca-vazia]');
    const total = selecaoSprint.querySelector('[data-sup-sprint-selecionados]');
    const confirmar = selecaoSprint.querySelector('button[type="submit"]');
    const nomeDestino = selecaoSprint.querySelector('[data-sup-sprint-nome-destino]');
    const normalizar = texto => texto.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
    const cards = Array.from(selecaoSprint.querySelectorAll('[data-sup-sprint-card]'), opcao => ({
      opcao, checkbox: opcao.querySelector('input'), texto: normalizar(opcao.textContent),
    }));
    busca.hidden = false;
    campo.addEventListener('input', () => {
      const termos = normalizar(campo.value).trim().split(/\s+/);
      let visiveis = 0;
      for (const { opcao, texto } of cards) {
        opcao.hidden = !termos.every(termo => texto.includes(termo));
        if (!opcao.hidden) visiveis++;
      }
      vazio.hidden = visiveis !== 0;
    });
    function atualizarSelecao() {
      const selecionados = cards.filter(card => card.checkbox.checked).length;
      total.textContent = selecionados === 1 ? '1 card selecionado' : selecionados + ' cards selecionados';
      confirmar.disabled = selecionados === 0 && !selecaoSprint.hasAttribute('data-sup-permite-vazio');
      if (nomeDestino) nomeDestino.required = selecionados > 0;
    }
    selecaoSprint.addEventListener('change', atualizarSelecao);
    atualizarSelecao();
  }

  const quadro = document.querySelector('[data-sup-quadro]');
  if (quadro) {
    const filtros = document.querySelector('.sup-quadro-expandir');
    filtros.hidden = false;
    filtros.addEventListener('click', () => {
      const aberto = filtros.getAttribute('aria-expanded') === 'true';
      filtros.setAttribute('aria-expanded', String(!aberto));
    });

    let cartaoAtual = null;
    let movimentos = new Map();

    function limparArraste() {
      cartaoAtual?.classList.remove('sup-quadro-arrastando');
      for (const coluna of quadro.querySelectorAll('[data-etapa]')) coluna.removeAttribute('data-aceita-tarefa');
      cartaoAtual = null;
      movimentos.clear();
    }

    // Delegar ao quadro mantém o arraste nos cartões recebidos depois da abertura.
    quadro.addEventListener('dragstart', event => {
      const cartao = event.target;
      if (!cartao.matches('[data-cartao-movivel]')) return;
      cartaoAtual = cartao;
      movimentos = new Map(Array.from(
        cartao.querySelectorAll('button[name="status"], a[data-mover-para]'),
        controle => [controle.dataset.moverPara || controle.value, controle],
      ));
      event.dataTransfer.setData('text/plain', cartao.id);
      event.dataTransfer.effectAllowed = 'move';
      cartao.classList.add('sup-quadro-arrastando');
      for (const coluna of quadro.querySelectorAll('[data-etapa]')) {
        coluna.toggleAttribute('data-aceita-tarefa', movimentos.has(coluna.dataset.etapa));
      }
    });
    quadro.addEventListener('dragend', limparArraste);

    quadro.addEventListener('dragover', event => {
      const etapa = event.target.closest('[data-etapa]')?.dataset.etapa;
      if (!movimentos.has(etapa)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
    });
    quadro.addEventListener('drop', event => {
      const etapa = event.target.closest('[data-etapa]')?.dataset.etapa;
      const controle = movimentos.get(etapa);
      if (!controle) return;
      event.preventDefault();
      limparArraste();
      if (controle.matches('a')) window.location.assign(controle.href);
      else controle.form.requestSubmit(controle);
    });

    const progresso = document.querySelector('[data-sup-progresso]');
    const aviso = document.querySelector('[data-sup-aviso-quadro]');
    const sprints = document.querySelector('[data-sup-sprints]');
    const criterios = document.querySelector('.sup-quadro-criterios');
    const filtroSprint = sprints?.querySelector('[data-sup-filtro-sprint]');
    if (filtroSprint) criterios.prepend(filtroSprint);
    const atalhos = document.querySelector('[data-sup-pendencias]');
    const contadores = atalhos?.querySelectorAll('[data-sup-contagem-pendencia]') ?? [];
    const dialogApagar = document.querySelector('[data-sup-dialog-apagar]');
    const intervalo = 2000;
    let espera = intervalo;
    let etag = '"' + quadro.dataset.revisao + '"';
    let timer;
    let consulta = null;
    let saindo = false;
    let conteudoSprints;

    function pausar() {
      clearTimeout(timer);
      consulta?.abort();
      consulta = null;
    }

    function ocupado() {
      return cartaoAtual || dialogApagar?.open || quadro.querySelector('details[open]');
    }

    function agendar(atraso) {
      clearTimeout(timer);
      if (!document.hidden && !saindo && !consulta && !ocupado()) {
        timer = setTimeout(atualizar, atraso);
      }
    }

    function recarregarSessao() {
      // A identidade ou o acesso mudou em outra aba. Descarte a visão anterior.
      saindo = true;
      quadro.replaceChildren();
      progresso.replaceChildren();
      sprints?.replaceChildren();
      filtroSprint?.remove();
      document.querySelector('.sup-quadro-resumo-filtros')?.remove();
      if (atalhos) atalhos.hidden = true;
      window.location.replace(quadro.dataset.pagina);
    }

    // O calendário chega junto com as sprints. Mantenha o foco e a seleção ainda não aplicada.
    function atualizarFiltroSprint() {
      const campo = sprints.querySelector('[data-sup-filtro-sprint]');
      if (!campo || !filtroSprint) return;
      campo.remove();
      const seletor = filtroSprint.querySelector('select');
      const opcoes = campo.querySelector('select');
      if (seletor.innerHTML === opcoes.innerHTML) return;
      const valor = seletor.value;
      seletor.replaceChildren(...opcoes.childNodes);
      if (Array.from(seletor.options).some(opcao => opcao.value === valor)) seletor.value = valor;
    }

    function aplicar(dados) {
      // Preserve o foco de teclado quando o mesmo controle continuar disponível.
      const foco = document.activeElement;
      const cartao = foco?.closest('.sup-quadro-cartao');
      const controles = 'a, summary, [data-sup-apagar]';
      const indice = cartao ? Array.from(cartao.querySelectorAll(controles)).indexOf(foco) : -1;
      quadro.innerHTML = dados.colunas;
      progresso.innerHTML = dados.progresso;
      progresso.hidden = !progresso.querySelector('progress');
      if (sprints && typeof dados.sprints === 'string' && dados.sprints !== conteudoSprints) {
        const atalho = sprints.contains(foco) ? foco.id : null;
        sprints.innerHTML = dados.sprints;
        atualizarFiltroSprint();
        conteudoSprints = dados.sprints;
        if (atalho) document.getElementById(atalho)?.focus({preventScroll: true});
      }
      for (const contador of contadores) {
        const total = dados.pendencias?.[contador.dataset.supContagemPendencia];
        if (Number.isInteger(total) && contador.textContent !== String(total)) {
          contador.textContent = String(total);
        }
      }
      if (cartao) {
        const novo = document.getElementById(cartao.id);
        const controle = novo?.querySelectorAll(controles)[indice];
        (controle || novo)?.focus({preventScroll: true});
      }
    }

    async function atualizar() {
      if (document.hidden || saindo || consulta || ocupado()) return;
      const controle = new AbortController();
      consulta = controle;
      const limite = setTimeout(() => controle.abort(), 10000);
      try {
        const resposta = await fetch(quadro.dataset.atualizacoes, {
          signal: controle.signal, cache: 'no-store', mode: 'same-origin', redirect: 'manual',
          headers: {Accept: 'application/json', 'If-None-Match': etag},
        });
        if (consulta !== controle) return;
        if (resposta.type === 'opaqueredirect' || resposta.redirected || [401, 403].includes(resposta.status)) {
          return recarregarSessao();
        }
        if (resposta.status !== 304) {
          const novaTag = resposta.headers.get('ETag');
          if (!resposta.ok || !novaTag) throw new Error('Quadro indisponível');
          const dados = await resposta.json();
          if (consulta !== controle || document.hidden || saindo) return;
          if (dados.perfil !== quadro.dataset.perfil) return recarregarSessao();
          // O usuário pode ter iniciado uma ação enquanto aguardava a resposta.
          if (ocupado()) return;
          aplicar(dados);
          etag = novaTag;
        }
        const sinal = resposta.headers.get('X-Quadro-Avisos');
        if (sinal) document.dispatchEvent(new CustomEvent('ija:quadro-avisos', {detail: sinal}));
        espera = intervalo;
        aviso.hidden = true;
      } catch {
        if (consulta !== controle) return;
        espera = Math.min(espera * 2, 30000);
        aviso.textContent = 'Não foi possível atualizar o quadro. Tentando reconectar…';
        aviso.hidden = false;
      } finally {
        clearTimeout(limite);
        if (consulta === controle) {
          consulta = null;
          agendar(espera);
        }
      }
    }

    function sairDoQuadro() {
      saindo = true;
      pausar();
    }

    if (dialogApagar) {
      const form = dialogApagar.querySelector('form');
      const titulo = dialogApagar.querySelector('[data-sup-tarefa-apagar]');
      const cancelar = dialogApagar.querySelector('[data-sup-cancelar-apagar]');
      let acionador;
      quadro.addEventListener('click', event => {
        const botao = event.target.closest('[data-sup-apagar]');
        if (!botao) return;
        form.action = botao.dataset.url;
        form.elements.versao.value = botao.dataset.versao;
        titulo.textContent = botao.dataset.tarefa;
        acionador = botao;
        dialogApagar.showModal();
        pausar();
      });
      cancelar.addEventListener('click', () => dialogApagar.close());
      dialogApagar.addEventListener('close', () => {
        acionador?.focus({preventScroll: true});
        agendar(0);
      });
      form.addEventListener('submit', sairDoQuadro);
    }

    quadro.addEventListener('toggle', () => agendar(0), true);
    quadro.addEventListener('dragend', () => agendar(0));
    quadro.addEventListener('submit', sairDoQuadro);
    document.addEventListener('visibilitychange', () => document.hidden ? pausar() : agendar(0));
    window.addEventListener('pagehide', pausar);
    window.addEventListener('pageshow', event => {
      if (event.persisted) {
        saindo = false;
        agendar(0);
      }
    });
    window.addEventListener('online', () => agendar(0));
    agendar(intervalo);
  }
})();
