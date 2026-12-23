/* O quadro e a página de conversa compartilham a visualização das respostas. */
(() => {
  function element(tag, text, className) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text != null) el.textContent = text;
    return el;
  }
  function meter(parent, label, value, total) {
    const row = element('div', null, 'azul-bar');
    const bar = element('progress');
    bar.max = Math.max(1, total);
    bar.value = value;
    bar.setAttribute('aria-label', label);
    row.append(element('span', label), element('strong', value), bar);
    parent.append(row);
  }
  function render(bubble, board) {
    if (!board || typeof board.titulo !== 'string') return;
    const section = element('div', null, 'azul-board-result');
    const title = element('div', board.titulo, 'azul-board-title');
    title.append(element('time', board.horario));
    section.append(title);
    const progress = board.progresso;
    if (progress) {
      const done = Math.round(100 * progress.concluidas / Math.max(1, progress.total));
      meter(section, done + '% concluído', progress.concluidas, progress.total);
      section.querySelector('strong').textContent += ' / ' + progress.total;
    }
    if (Array.isArray(board.pessoas)) {
      for (const person of board.pessoas.slice(0, 10)) meter(section, person.nome, person.total, board.pessoas[0].total);
    }
    if (Array.isArray(board.cards) && board.cards.length) {
      const cards = element('div', null, 'azul-card-list');
      for (const card of board.cards.slice(0, 5)) {
        if (typeof card.url !== 'string' || !card.url.startsWith('/')) continue;
        const url = new URL(card.url, location.origin);
        if (url.origin !== location.origin || !url.pathname.startsWith('/suporte-interno/')) continue;
        const link = element('a');
        link.href = url.pathname;
        const number = element('span', '#' + card.id, 'azul-task-id');
        const info = element('span');
        const details = [card.etapa, card.responsavel];
        if (card.dias >= 3) details.push(card.dias + 'd sem atualização');
        info.append(element('strong', card.titulo), element('span', details.join(' · ')));
        if (card.prioridade === 'Alta') {
          link.className = 'azul-priority';
          number.append(element('span', 'Alta'));
        }
        link.append(number, info, element('i', null, 'bi bi-chevron-right'));
        cards.append(link);
      }
      section.append(cards);
    }
    if (board.analise) {
      section.append(element('span', board.analise === 'ia' ? 'Sugestão da IA' : 'Sugestão com base nos indicadores locais', 'azul-source'));
    }
    bubble.append(section);
    bubble.dataset.formatted = '1';
  }

  document.querySelectorAll('[data-azul-help]').forEach(root => {
    root.azulRenderBoard = render;
    const input = root.querySelector('textarea');
    for (const button of root.querySelectorAll('[data-draft-task]')) {
      button.addEventListener('click', () => {
        button.closest('details')?.removeAttribute('open');
        if (input.disabled) return;
        if (!/^crie uma tarefa/i.test(input.value)) input.value = 'Crie uma tarefa para ' + input.value.trimStart();
        input.dispatchEvent(new Event('input', {bubbles:true}));
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      });
    }
    root.azulHistory = (threads, activate) => {
      const list = root.querySelector('[data-threads]');
      list.replaceChildren();
      if (!threads.length) {
        list.append(element('small', 'Sem conversas anteriores nesta aba'));
        return;
      }
      list.append(element('small', 'Conversas desta aba'));
      threads.forEach((thread, index) => {
        const question = thread.transcript.find(item => item.role === 'user');
        if (!question) return;
        const button = element('button', question.content.slice(0, 80));
        button.title = question.content.slice(0, 150);
        button.type = 'button';
        button.addEventListener('click', () => activate(index));
        list.append(button);
      });
    };
    const more = root.querySelector('.azul-more');
    document.addEventListener('click', e => {
      if (!more.contains(e.target) || e.target.closest('button, a')) more.open = false;
    });
    if (!root.dataset.dock) {
      more.addEventListener('keydown', e => {
        if (e.key === 'Escape') { more.open = false; more.querySelector('summary').focus(); }
      });
      return;
    }
    const panel = root.querySelector('.azul-panel');
    const resize = root.querySelector('.azul-resize');
    const expand = root.querySelector('[data-expand]');
    const drawer = root.querySelector('.azul-suggestions-drawer');
    const subtitle = root.querySelector('[data-subtitle]');
    const context = subtitle.textContent;
    const widthKey = 'azul-panel-width';
    const mobile = matchMedia('(max-width: 991.98px)');
    const pilot = root.dataset.agentId === 'azul' && root.querySelector('[data-azul-navigation]');
    const inCall = () => !!pilot && !panel.hidden && root.dataset.voiceCallOpen === '1';
    let width = 402;
    try { width = Number(localStorage.getItem(widthKey)) || width; } catch (_) {}
    let drag = null;
    const boardHeader = document.querySelector('.sup-quadro-cabecalho');
    let opened = false, restoreSidebar = false;
    function fitPage(calling) {
      const body = document.body;
      const needsSpace = !!(boardHeader || calling) && !panel.hidden && !mobile.matches;
      if (needsSpace && !opened && !body.classList.contains('sidebar-collapsed')) {
        // O menu acompanha a classe do body. Não alterar a preferência salva.
        restoreSidebar = innerWidth - panel.offsetWidth < 1120;
        if (restoreSidebar) body.classList.add('sidebar-collapsed');
      }
      if (restoreSidebar && !needsSpace) {
        body.classList.remove('sidebar-collapsed');
        restoreSidebar = false;
      }
      opened = needsSpace;
    }
    function setWidth(value, persist) {
      const max = Math.min(740, Math.floor(innerWidth * .46));
      const px = Math.max(344, Math.min(value, max));
      document.documentElement.style.setProperty('--azul-width', px + 'px');
      resize.setAttribute('aria-valuemin', '344');
      resize.setAttribute('aria-valuemax', String(Math.max(max, 344)));
      resize.setAttribute('aria-valuenow', String(px));
      resize.setAttribute('aria-valuetext', px + ' pixels');
      if (persist) {
        width = px;
        try { localStorage.setItem(widthKey, String(px)); } catch (_) {}
      }
    }
    function update() {
      const full = root.dataset.expanded === '1';
      // Preserve the previous panel size while the caller uses the page underneath.
      const calling = inCall();
      const modal = !panel.hidden && !calling && (full || mobile.matches);
      document.body.classList.toggle('azul-dock-call', calling);
      document.body.classList.toggle('azul-side-open', !panel.hidden && !modal && !mobile.matches);
      document.body.classList.toggle('azul-full-open', modal);
      fitPage(calling);
      if (modal) {
        panel.setAttribute('role', 'dialog');
        panel.setAttribute('aria-modal', 'true');
      } else {
        panel.removeAttribute('role');
        panel.removeAttribute('aria-modal');
      }
      for (const el of document.querySelectorAll('body > .app-wrapper,body > .navbar')) {
        if (modal && !el.inert) { el.inert = true; el.dataset.azulInert = '1'; }
        if (!modal && el.dataset.azulInert) { el.inert = false; delete el.dataset.azulInert; }
      }
      expand.setAttribute('aria-pressed', String(full));
      expand.title = full ? 'Voltar ao painel lateral' : 'Tela cheia';
      expand.setAttribute('aria-label', expand.title);
      expand.firstElementChild.className = 'bi ' + (full ? 'bi-arrows-angle-contract' : 'bi-arrows-fullscreen');
      if (panel.hidden || calling) { more.open = false; drawer.open = false; }
    }
    expand.addEventListener('click', () => {
      root.dataset.expanded = root.dataset.expanded === '1' ? '0' : '1';
      update();
    });
    resize.addEventListener('pointerdown', e => {
      if (e.button !== 0 || drag !== null) return;
      resize.setPointerCapture(e.pointerId);
      drag = e.pointerId;
    });
    resize.addEventListener('pointermove', e => {
      if (e.pointerId === drag) setWidth(innerWidth - e.clientX, false);
    });
    resize.addEventListener('lostpointercapture', () => {
      drag = null;
      setWidth(panel.offsetWidth, true);
    });
    resize.addEventListener('keydown', e => {
      const delta = {ArrowLeft:24, ArrowRight:-24, Home:-innerWidth, End:innerWidth}[e.key];
      if (!delta) return;
      e.preventDefault();
      setWidth(panel.offsetWidth + delta, true);
    });
    window.addEventListener('resize', () => setWidth(width, false));
    mobile.addEventListener('change', update);
    new MutationObserver(update).observe(panel, {attributes:true, attributeFilter:['hidden']});
    if (pilot) new MutationObserver(update).observe(root, {attributes:true, attributeFilter:['data-voice-call-open']});
    new MutationObserver(() => {
      subtitle.textContent = {listen:'Ouvindo…', think:'Pensando…', speak:'Falando…'}[root.dataset.droneState] || context;
    }).observe(root, {attributes:true, attributeFilter:['data-drone-state']});
    document.addEventListener('click', e => {
      if (e.target.closest('.azul-dock a') && (mobile.matches || root.dataset.expanded === '1')) {
        root.dispatchEvent(new CustomEvent('azul:close'));
      }
      if (!drawer.contains(e.target)) drawer.open = false;
    });
    root.addEventListener('keydown', e => {
      if (e.key !== 'Escape') return;
      if (more.open || drawer.open) {
        const menu = more.open ? more : drawer;
        menu.open = false;
        menu.querySelector('summary').focus();
      } else if (root.dataset.expanded === '1' && !mobile.matches && !inCall()) {
        expand.click();
      } else return;
      e.stopImmediatePropagation();
    }, true);
    root.azulDock = {
      start(toggle) {
        if (boardHeader) {
          toggle.title = 'Conversar com a Azul';
          toggle.setAttribute('aria-label', toggle.title);
          toggle.classList.add('azul-help', 'azul-in-board');
          boardHeader.insertBefore(toggle, boardHeader.lastElementChild);
        }
        setWidth(width, false);
        update();
      },
      update,
    };
  });
})();
