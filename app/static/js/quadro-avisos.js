(() => {
  'use strict';

  const config = document.getElementById('quadro-avisos-config');
  const caixa = document.querySelector('[data-quadro-aviso]');
  const abrir = caixa.querySelector('[data-quadro-abrir]');
  const inicial = JSON.parse(config.textContent);
  const outros = Math.max(0, Number(config.dataset.notificacoes) - inicial.total);
  const noQuadro = Boolean(document.querySelector('[data-sup-quadro]'));
  const chave = 'ija.quadro.avisado.' + inicial.usuario;
  let ultimoExibido = 0;
  let sinal;
  let ocultar;
  let timer;
  let consulta;
  let encerrado = false;

  function fechar() {
    clearTimeout(ocultar);
    caixa.hidden = true;
  }

  function ocultarDepois() {
    clearTimeout(ocultar);
    if (!caixa.matches(':hover, :focus-within')) ocultar = setTimeout(fechar, 10000);
  }

  caixa.querySelector('button').addEventListener('click', fechar);
  caixa.addEventListener('mouseenter', () => clearTimeout(ocultar));
  caixa.addEventListener('mouseleave', ocultarDepois);
  caixa.addEventListener('focusin', () => clearTimeout(ocultar));
  caixa.addEventListener('focusout', () => setTimeout(ocultarDepois, 0));

  function anunciar(aviso) {
    const atual = sinal;
    // As abas compartilham somente o ID do último aviso, nunca o conteúdo da tarefa.
    function exibirUmaVez() {
      if (encerrado || atual !== sinal || aviso.id <= ultimoExibido) return;
      if (document.hidden) {
        sinal = null;
        return;
      }
      try {
        if (aviso.id <= Number(localStorage.getItem(chave))) return;
        localStorage.setItem(chave, String(aviso.id));
      } catch {
        // Com armazenamento desativado, mantenha o controle nesta página.
      }
      ultimoExibido = aviso.id;
      caixa.querySelector('[data-quadro-titulo]').textContent = aviso.titulo;
      caixa.querySelector('[data-quadro-mensagem]').textContent = aviso.mensagem;
      abrir.href = aviso.url;
      caixa.hidden = false;
      ocultarDepois();
    }
    if (navigator.locks) navigator.locks.request(chave, exibirUmaVez).catch(exibirUmaVez);
    else exibirUmaVez();
  }

  function contador(destino, classe, valor) {
    let elemento = destino.querySelector('.' + classe.split(' ')[0]);
    if (!valor) {
      elemento?.remove();
      return;
    }
    if (!elemento) {
      elemento = document.createElement('span');
      elemento.className = classe;
      destino.append(elemento);
    }
    elemento.textContent = valor;
  }

  function atualizar(dados) {
    if (dados.usuario !== inicial.usuario) return encerrar();
    const novoSinal = dados.total + ':' + (dados.ultimo?.id || 0);
    if (sinal === novoSinal) return;
    sinal = novoSinal;

    const pendentes = document.querySelector('[data-quadro-pendentes]');
    if (pendentes) {
      pendentes.textContent = dados.total;
      pendentes.hidden = !dados.total;
    }
    const total = outros + dados.total;
    const label = total ? 'Notificações (' + total + (total === 1 ? ' não lida)' : ' não lidas)') : 'Notificações';
    for (const link of document.querySelectorAll('[data-menu-key="notificacoes"], [data-shortcut-key="notificacoes"]')) {
      link.title = label;
      link.setAttribute('aria-label', label);
      contador(link, 'badge bg-danger ms-auto rounded-pill', total);
      const grupo = link.closest('.sidebar-group')?.querySelector(':scope > button');
      if (grupo) contador(grupo, 'sidebar-count', total);
    }
    if (!dados.ultimo || dados.ultimo.id !== ultimoExibido) fechar();
    if (dados.ultimo) anunciar(dados.ultimo);
  }

  function pausar() {
    clearTimeout(timer);
    consulta?.abort();
    consulta = null;
  }

  function encerrar() {
    encerrado = true;
    pausar();
    fechar();
  }

  function agendar(atraso) {
    clearTimeout(timer);
    if (!encerrado && !document.hidden && !consulta) timer = setTimeout(consultar, atraso);
  }

  async function consultar() {
    if (encerrado || document.hidden || consulta) return;
    const controle = new AbortController();
    consulta = controle;
    const limite = setTimeout(() => controle.abort(), 10000);
    let atraso = 8000;
    try {
      const resposta = await fetch(config.dataset.url, {
        signal: controle.signal, cache: 'no-store', mode: 'same-origin', redirect: 'manual',
        headers: {Accept: 'application/json'},
      });
      if (consulta !== controle) return;
      if (resposta.type === 'opaqueredirect' || resposta.redirected || [401, 403].includes(resposta.status)) {
        return encerrar();
      }
      if (!resposta.ok) throw new Error();
      const dados = await resposta.json();
      if (consulta === controle && !document.hidden) atualizar(dados);
    } catch {
      atraso = 30000;
    } finally {
      clearTimeout(limite);
      if (consulta === controle) {
        consulta = null;
        if (!noQuadro) agendar(atraso);
      }
    }
  }

  // No Kanban, aproveite a consulta das colunas. Nas demais telas, consulte só os avisos.
  document.addEventListener('ija:quadro-avisos', event => {
    if (event.detail !== sinal) agendar(0);
  });
  document.addEventListener('visibilitychange', () => document.hidden ? pausar() : agendar(0));
  window.addEventListener('online', () => agendar(0));
  window.addEventListener('pagehide', pausar);
  window.addEventListener('pageshow', event => {
    if (event.persisted) agendar(0);
  });
  if (!document.hidden) atualizar(inicial);
  if (!noQuadro) agendar(8000);
})();
