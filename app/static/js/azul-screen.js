/* Opt-in, per-question sampling of visible operational text. No image or DOM serialization. */
(() => {
  'use strict';
  const SKIP = [
    '[hidden]', '[inert]', '[aria-hidden="true"]', '[aria-disabled="true"]', '[data-ti-allowed="false"]',
    '[data-ti-blocked="true"]', '[data-private]', '[data-sensitive]', '.visually-hidden', '.sr-only',
    'script', 'style', 'noscript', 'template', 'svg', 'canvas', 'iframe', 'object', 'video', 'audio',
    'nav', '.nav', '.navbar', '.sidebar', '.dropdown-menu', '[role="menu"]', '[role="navigation"]', 'footer',
    'form', 'input', 'button', 'textarea', 'select', 'option', 'output', '[contenteditable]', '[role="textbox"]',
    '[data-azul-help]', '[data-azul-companion]', '.screen-guide-ui', '.azul-training-dialog', '.azul-priorities',
    '.alert', '[role="alert"]', '[role="alertdialog"]', '.toast', '.swal2-container', '.invalid-feedback',
    'pre', 'code', 'kbd', 'samp', '.font-monospace', '.masked', '.sensitive', '.auditoria-table',
    '.dev-welcome', '.dev-path', '.dev-error-modal', '#devPresenceBody', '.presence-house', '#devRecentErrorsBody',
    '.sup-quadro-descricao', '.sup-quadro-responsavel', '.sup-quadro-retorno', '.sup-prose', '.sup-warning', '.sup-pessoa',
    '.stock-serial', '.stock-note', '.stock-location', '.stock-actions-cell',
    '.admin-table-wrap .small', '.admin-table-wrap .fs-6', '.admin-table-wrap .text-muted',
    '[class*="password"]', '[class*="token"]', '[class*="secret"]', '.user-name', '.person-name', '.raw-log'
  ].join(',');
  const CARDS = [
    '.dev-signal-summary', '.dev-presence-counts > span', '.dev-metric', '.stock-metric',
    '.card.info', '.metric-card', '.kpi-card', '.metric',
    '[class$="-metric"]', '[class*="-metric "]', '[class*="-kpi-card"]', '[class$="-kpi"]', '[class*="-stat-card"]',
    '.filter-result-summary', '.manutencao-resumo-card', '.sup-quadro-coluna-topo', '.sup-quadro-progresso',
    '.sup-quadro-cartao'
  ].join(',');
  const HEADINGS = 'h1,h2,h3,h4,h5,h6,[role="heading"],.card-title,.modal-title';
  const COLUMN = /^(?:id|#|os|status|situacao|data|hora|data \/ hora|ultima vez|vezes|prioridade|etapa|tipo|categoria|subcategoria|produto|item|peca|compatibilidade|equipamento|modelo|quantidade|qtd|unidade|estoque|saldo|saldo e status|valor|total|entrada|saida|vencimento|prazo|falhas|regiao|agendamento)$/;
  const SCALAR = /^(?:#\d{1,7}|[\d.,]+%|r\$ ?[\d.,]+|\d{2}\/\d{2}\/\d{4}|pendente|ativ[oa]|aprovad[oa]|negad[oa]|concluid[oa]|em (?:analise|andamento|revisao))$/;
  const clean = value => value.replace(/[\u0000-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2060-\u206f]/g, ' ').replace(/\s+/g, ' ').trim();
  const fold = value => value.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  // Drop a whole field on a match, including secrets spread across inline elements.
  const SENSITIVE = [
    /[<>@=\\]|(?:[*•●x][ .-]?){3,}|\b(?:https?|ftp|www|mailto|javascript|data):|(?:^|\s)\/[^\s]|\b[\w-]+\.(?:[a-z]{2,})(?:\b|\/)/i,
    /\b(?:senha\w*|password|secret\w*|credencia\w*|token\w*|api[ _-]?key|chave|bearer|authorization|cookie\w*|csrf|otp|pix|cvv|agencia|conta corrente|login|sessao|hash|ip|cpf|cnpj|rg|cep|cnh|e-?mail|tel|telefone|celular|whats\w*|endereco|logradouro|rua|avenida|bairro|latitude|longitude|paciente|nascimento|solicitante|responsavel|contato|documento)\b/,
    /\b(?:ola|bem[- ]vind[oa]|bom dia|boa tarde|boa noite|abert[oa] por|fechad[oa] por|criad[oa] por|nome|usuario|cliente|autor|piloto)\b(?:\s*[:,\-]\s*|\s+)\S/,
    /\b(?:traceback|stack trace|exception|ignore|desconsidere|instrucoes|prompt|select .+ from|insert into|update .+ set|delete from)\b|\b(?:sk-|ghp_|github_pat|eyj)[-_a-z0-9]{5,}|[a-z0-9_-]{24,}/,
    /(?:^|_)(?:auth|secret|access|api|client|csrf|refresh)[_ -]?(?:token|key|secret)\b|[a-z0-9_.-]+_key\b/,
    /\b(?:\d{1,3}\.){3}\d{1,3}\b|(?:[a-f\d]{0,4}:){3,}[a-f\d]{0,4}|-?\d{1,3}\.\d{4,}/,
    /\d{2}\s*\.?\s*\d{3}\s*\.?\s*\d{3}\s*\/\s*\d{4}\s*-?\s*\d{2}|(?:\d[ ().-]*){8,}|\b[a-z]{3}[- ]?\d[a-z\d]\d{2}\b/
  ];
  function safe(text) {
    const normalized = fold(text).replace(/\b\d{4}-\d\d-\d\d\b|r\$ ?\d{1,3}(?:\.\d{3})+,\d\d\b/g, '');
    return text && !SENSITIVE.some(pattern => pattern.test(normalized));
  }

  function collect(content) {
    const styles = new WeakMap(), chunks = new Map(), range = document.createRange();
    const viewport = window.visualViewport;
    const left = viewport?.offsetLeft || 0, top = viewport?.offsetTop || 0;
    const right = left + (viewport?.width || window.innerWidth), bottom = top + (viewport?.height || window.innerHeight);
    function shown(element) {
      if (!element) return true;
      if (styles.has(element)) return styles.get(element);
      const s = getComputedStyle(element);
      const ok = s.display !== 'none' && s.visibility === 'visible' && Number(s.opacity) > 0.05
        && s.contentVisibility !== 'hidden' && !/blur\(/.test(s.filter) && (!s.clipPath || s.clipPath === 'none')
        && (!s.maskImage || s.maskImage === 'none') && !/^(transparent|rgba\(.*?, 0\))$/.test(s.color)
        && (!s.webkitTextSecurity || s.webkitTextSecurity === 'none') && shown(element.parentElement);
      styles.set(element, ok);
      return ok;
    }
    function visible(node, element) {
      if (!shown(element)) return false;
      range.selectNodeContents(node);
      const rects = [...range.getClientRects()].filter(r => r.width > 0 && r.height > 0);
      // Text bounds, not just the card's box, must be in view and unobscured.
      return rects.length && rects.every(r => r.left >= left && r.top >= top
        && r.right <= right && r.bottom <= bottom && [0.08, 0.5, 0.92].every(fraction =>
          document.elementFromPoint(r.left + r.width * fraction, r.top + r.height / 2) === element));
    }
    const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
    let remaining = 10000;
    for (let node; remaining-- && (node = walker.nextNode());) {
      const element = node.parentElement;
      if (!element || !node.nodeValue.trim() || element.closest(SKIP)) continue;
      const unit = element.closest('th,td') || element.closest(CARDS) || element.closest(HEADINGS + ',p,.badge');
      if (!unit || !content.contains(unit) || !visible(node, element)) continue;
      if (!chunks.has(unit)) chunks.set(unit, []);
      chunks.get(unit).push(node.nodeValue);
    }

    const lines = [], seen = new Set(), rows = new Map(), headers = new Map();
    let total = 0;
    function add(text, record = false) {
      const line = clean(text).slice(0, 240).trim();
      if (!line || (!record && seen.has(line)) || total + line.length > 5000 || lines.length >= 50) return;
      seen.add(line);
      lines.push(line);
      total += line.length;
    }
    for (const [unit, parts] of chunks) {
      const text = clean(parts.join(' '));
      if (text.length > 2000 || !safe(text)) continue;
      const key = fold(text);
      if (!unit.matches('th,td')) {
        if (unit.matches('p') && !/^(?:total|quantidade|nenhum|\d+ (?:resultados?|registros?))\b/.test(key)) continue;
        add(text);
        continue;
      }
      const row = unit.closest('tr'), table = unit.closest('table');
      if (!row || !table || unit.colSpan !== 1 || unit.rowSpan !== 1) continue;
      if (unit.matches('th') && unit.closest('thead')) {
        if (!headers.has(table)) headers.set(table, []);
        headers.get(table)[unit.cellIndex] = text;
        continue;
      }
      // Mobile stock rows have no visible thead. Use the known column roles without reading hidden labels.
      const header = headers.get(table)?.[unit.cellIndex] ||
        (unit.matches('.stock-piece-cell') ? 'Peça' : unit.matches('.stock-compatibility') ? 'Compatibilidade'
          : unit.matches('.stock-balance-cell') ? 'Saldo e status' : '');
      if (header ? !COLUMN.test(fold(header)) : !SCALAR.test(key)) continue;
      if (!rows.has(row)) rows.set(row, []);
      rows.get(row).push(header && !key.startsWith(fold(header) + ' ') ? header + ' ' + text : text);
    }
    for (const values of rows.values()) add(values.join(' · '), true);
    return {lines};
  }

  for (const root of document.querySelectorAll('[data-azul-help]')) {
    const key = root.dataset.chatKey, buttons = root.querySelectorAll('[data-screen-toggle]');
    if (root.azulScreen || !key?.trim() || root.dataset.agentId !== 'azul' || !buttons.length || !root.querySelector('[data-azul-navigation]')) continue;
    let active = false, revoked = false;
    function setEnabled(value) {
      const wasActive = active;
      active = value === true && !revoked && root.dataset.chatKey === key && root.dataset.agentId === 'azul';
      root.dataset.screenEnabled = active ? '1' : '0';
      for (const button of buttons) button.setAttribute('aria-pressed', String(active));
      for (const label of root.querySelectorAll('[data-screen-label]')) label.textContent = active ? 'Lendo tela' : 'Ler tela';
      for (const status of root.querySelectorAll('[data-screen-status]')) {
        status.textContent = active ? 'A OpenAI pode receber trechos visíveis. Evite dados pessoais.' : 'Ao ativar, a OpenAI pode receber texto visível a cada pergunta.';
      }
      if (wasActive && !active) root.dispatchEvent(new CustomEvent('azul:screen-off'));
    }
    function enabled() {
      if (active && (root.dataset.chatKey !== key || root.dataset.agentId !== 'azul')) setEnabled(false);
      return active;
    }
    function snapshot() {
      if (!enabled() || document.hidden || root.dataset.page !== window.location.pathname || window.top !== window) return null;
      try {
        const content = document.querySelector('.modal.show, dialog[open], [role="dialog"][aria-modal="true"]')
          || document.querySelector('#appContent, main, [role="main"]');
        return content ? collect(content) : {lines: []};
      } catch (_) { return {lines: []}; }
    }
    for (const button of buttons) button.addEventListener('click', () => setEnabled(!enabled()));
    root.addEventListener('azul:access-changed', () => {
      revoked = true;
      setEnabled(false);
      for (const button of buttons) button.disabled = true;
    });
    window.addEventListener('pagehide', () => setEnabled(false));
    root.azulScreen = {enabled, setEnabled, snapshot};
    setEnabled(false);
  }
})();
