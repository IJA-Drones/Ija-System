/* Spoken actions are local. Only the controls reviewed here can have an effect.
   Neither the transcript nor a model can supply selectors, URLs or form actions. */
(() => {
  'use strict';
  const dates = {data_ini:['date','Data agendamento de'], data_fim:['date','Data agendamento até']};
  const types = {status:['select','Status'], tipo_visita:['select','Tipo de visita'], tipo_imovel:['select','Tipo de imóvel']};
  const collapse = id => ['div[data-bs-toggle="collapse"][data-bs-target="#' + id + '"]', 'Filtros'];
  const clearFilters = selector => [selector, 'Limpar filtros', 'self'];
  const pages = {
    estoque_listar:{
      search:'form.stock-filters',
      fields:{q:['search','Buscar peça ou modelo'], local:['text','Prateleira / local'], status:types.status},
      buttons:[['.stock-toolbar-actions a.btn-primary','Nova peça','estoque_novo'], clearFilters('form.stock-filters a.stock-clear')]
    },
    estoque_novo:{
      edit:'form.estoque-form-fields',
      fields:{modelo_peca:['text','Modelo da peça'], codigo_dji:['text','Código DJI'], prateleira_local:['text','Prateleira / local'],
        quantidade:['number','Quantidade'], status:types.status, observacoes:['textarea','Observações']}
    },
    agenda:{
      search:'#collapseFiltrosAgenda form',
      fields:{...types, ...dates, tipo_agenda:['select','Tipo na agenda'], foco:['select','Foco da ação'],
        mes:['select','Mês'], ano:['select','Ano']},
      buttons:[collapse('collapseFiltrosAgenda'), clearFilters('#collapseFiltrosAgenda a[title="Limpar filtros"]'),
        ...[['prev','Anterior'], ['next','Próximo'], ['today','Hoje'], ['dayGridMonth','Mês'], ['listWeek','Lista']]
          .map(([key, label]) => ['#calendar button.fc-' + key + '-button[type="button"]', label])]
    },
    kanban:{
      search:'form#quadro-filtros',
      fields:{minhas:['select','Responsável'], origem:['select','Tipo de tarefa'], canal:['select','Canal']},
      buttons:[['button.sup-quadro-expandir[type="button"][aria-controls="quadro-filtros"]','Filtros'],
        ['details[data-sup-sprints] > summary#quadro-opcoes-sprints','Sprints'],
        ['.sup-quadro-cabecalho a[aria-label="Nova tarefa interna"]','Nova tarefa','nova_tarefa'],
        clearFilters('.sup-quadro-resumo-filtros a.sup-link')]
    },
    nova_tarefa:{
      edit:'form#tarefa-form',
      fields:{titulo:['text','Título'], descricao:['textarea','O que fazer'], criterios:['textarea','Como conferir a entrega'],
        canal_origem:['select','Origem da demanda'], prioridade:['select','Prioridade']}
    },
    admin_dashboard:{
      search:'#collapseFiltros form',
      fields:{...types, ...dates, regiao:['select','Região'], apoio_cet:['select','Apoio CET'],
        retorno_automatico:['select','Retorno automático'], data_criacao_ini:['date','Criada de'], data_criacao_fim:['date','Criada até']},
      buttons:[collapse('collapseFiltros'), clearFilters('#collapseFiltros a.btn-outline-secondary')]
    },
    listar_clientes:{
      search:'#collapseFiltrosClientes form', fields:{sort:['select','Ordenar']},
      buttons:[collapse('collapseFiltrosClientes'), clearFilters('#collapseFiltrosClientes a.btn-outline-secondary')]
    },
    dev_dashboard:{
      fields:{devPresenceStatusFilter:['select','Status de presença'], devRecentStatusFilter:['select','Família HTTP'],
        devRouteStatusFilter:['select','Família HTTP das rotas'], devErrorSort:['select','Ordenar ocorrências']},
      buttons:[['#pane-erros button#devClearFilters[type="button"]','Limpar filtros'],
        ...[['operacao','Operação'], ['presenca','Presença'], ['erros','Erros'], ['infra','Infra']].map(([key,label]) => [
          '#devDashboardTabs button#tab-' + key + '[type="button"][data-bs-toggle="pill"][data-bs-target="#pane-' + key + '"]',
          'Aba ' + label])]
    }
  };
  const blocked = [
    '[hidden]', '[inert]', '[aria-hidden="true"]', '[aria-disabled="true"]', ':disabled', '.disabled',
    '[data-private]', '[data-sensitive]', '[data-ti-allowed="false"]', '[data-ti-blocked="true"]',
    '[contenteditable]', '[data-azul-help]', '[data-azul-companion]', '.visually-hidden', 'nav', '.sidebar',
    '[onclick]', '[onchange]', '[oninput]', '[download]', '[formaction]', '[formmethod]', '[formtarget]', '[data-url]'
  ].join(',');
  const unsafe = /[<>@\\\u0000-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2060-\u206f]|https?:|javascript:|\b(?:cpf|cnpj|senha|password|token|credenciais?|bearer|cookie|api[ _-]?key)\b|(?:\d[. ()-]*){9,}/i;
  const clean = text => text.replace(/\s+/g, ' ').trim();
  const fold = value => clean(value).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const fail = message => ({ok:false, message});
  const changed = () => fail('A tela ou o campo mudou. Peça novamente a ação.');
  function only(container, selector) {
    const matches = container.querySelectorAll(selector);
    return matches.length === 1 ? matches[0] : null;
  }
  function usable(el) {
    if (!el?.isConnected || el.readOnly || el.multiple || el.closest(blocked) || !el.getClientRects().length) return false;
    for (let node = el; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.display === 'none' || style.visibility !== 'visible' || style.pointerEvents === 'none'
          || Number(style.opacity) < 0.1 || style.contentVisibility === 'hidden') return false;
    }
    return true;
  }
  function reach(el) {
    el.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'});
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 &&
      el.contains(document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2));
  }
  function choices(select) {
    if (select.options.length > 150) return [];
    return Array.from(select.options).filter(option => !option.closest(blocked) && !option.disabled)
      .map(option => ({node:option, label:clean(option.label.replace(/^[^\p{L}\d]+/u,'')), value:option.value}))
      .filter(option => option.label && option.label.length <= 80 && !unsafe.test(option.label));
  }
  function samePath(url, path) {
    const target = new URL(url, window.location.href);
    return path && target.origin === window.location.origin && target.pathname === path &&
      !target.username && !target.password && !target.search && !target.hash;
  }
  function reviewedForm(content, spec, path) {
    const form = only(content, spec.search || spec.edit);
    if (form && usable(form) && form.method === (spec.search ? 'get' : 'post')
        && (!form.target || form.target === '_self') && !form.hasAttribute('onsubmit')
        && (!form.getAttribute('action') || samePath(form.action, path))) return form;
    return null;
  }
  // Bootstrap exposes fields before its opening transition is finished. A
  // second command must not hit-test the fields while they're still clipped.
  function afterOpening(el) {
    const target = el.getAttribute('data-bs-target');
    if (!target || !/^#collapseFiltros(?:Agenda|Clientes)?$/.test(target)) return;
    const group = document.getElementById(target.slice(1));
    if (!group?.classList.contains('collapsing')) return;
    return new Promise(resolve => {
      function done() {
        group.removeEventListener('shown.bs.collapse', done);
        clearTimeout(timeout);
        resolve(group.isConnected && group.classList.contains('show'));
      }
      const timeout = setTimeout(done, 1000);
      group.addEventListener('shown.bs.collapse', done, {once:true});
    });
  }
  function describe(page, paths) {
    const spec = pages[page], content = document.querySelector('#appContent,main,[role="main"]');
    if (!content) return [];
    const form = spec.search || spec.edit ? reviewedForm(content, spec, paths[page]) : null;
    const entries = [];
    for (const [selector,label,link] of spec.buttons || []) {
      const el = only(content, selector);
      if (!usable(el) || el.form) continue;
      const navigate = link === 'self' ? paths[page] : paths[link];
      if (link && (!navigate || !/^\/[a-z0-9_/-]+$/i.test(navigate) || navigate.includes('//') ||
          el.target || !el.hasAttribute('href') || !samePath(el.href, navigate))) continue;
      const state = el.getAttribute('aria-expanded');
      const meta = {kind:'button',label};
      if (label === 'Filtros' && state === 'false') meta.expand = true;
      entries.push({el, meta, navigate, state});
    }
    if (!form && page !== 'dev_dashboard') return entries;
    for (const [name,[type,label]] of Object.entries(spec.fields)) {
      const el = form ? only(form, '[name="' + name + '"]') : only(content, 'select#' + name);
      const expected = type === 'select' ? 'select-one' : type;
      if (!usable(el) || el.type !== expected || el.form !== form || el.autocomplete?.includes('password')) continue;
      const options = type === 'select' ? choices(el) : undefined;
      if (options && !options.length) continue;
      const meta = {kind:options ? 'select' : 'field', label, type};
      if (options) meta.options = options.map(option => option.label);
      if (!spec.edit) meta.filter = true;
      else if (!options && el.value) meta.occupied = true;
      entries.push({el, name, options, meta, state:el.value});
    }
    if (page === 'kanban') {
      const labels = new Map([['','Todos os cards'], ['revisao','Em revisão'], ['encerrar','Chamados a encerrar']]);
      const options = Array.from(form.querySelectorAll('input[type="radio"][name="pendencia"]'))
        .filter(el => usable(el) && el.form === form && labels.has(el.value))
        .map(node => ({node, label:labels.get(node.value), value:node.value}));
      if (options.length) entries.push({el:options[0].node, name:'pendencia', options, state:options.find(o => o.node.checked)?.value,
        meta:{kind:'select', type:'select', label:'Pendências', options:options.map(o => o.label), filter:true}});
    }
    if (page === 'estoque_novo') {
      for (const el of form.querySelectorAll('[data-compatibility-option] input[type="checkbox"][name="modelos_compativeis"]')) {
        if (entries.length >= 80) break;
        if (!usable(el) || el.form !== form || el.labels.length !== 1 || !usable(el.labels[0])) continue;
        const label = clean(el.labels[0].textContent);
        if (label && label.length <= 80 && !unsafe.test(label))
          entries.push({el, state:el.checked, meta:{kind:'check', type:'checkbox', label}});
      }
    }
    if (spec.search) {
      const el = only(form, 'button[type="submit"]');
      if (usable(el) && el.form === form && !el.name && /^(Filtrar|Aplicar)$/.test(clean(el.textContent)))
        entries.push({el, meta:{kind:'filter', label:clean(el.textContent)}});
    }
    return entries;
  }
  function sameEntry(old, now) {
    return now && now.el === old.el && now.state === old.state && now.navigate === old.navigate &&
      JSON.stringify(now.meta) === JSON.stringify(old.meta) &&
      !old.options?.some((o, i) => o.node !== now.options[i].node || o.value !== now.options[i].value);
  }
  function valueFor(entry, value) {
    if (typeof value !== 'string' || !value.trim() || value.length > 1500 || unsafe.test(value)) return null;
    if (entry.options) {
      const matched = entry.options.filter(option => fold(option.label) === fold(value));
      return matched.length === 1 ? matched[0] : null;
    }
    const {el} = entry;
    if (el.type === 'checkbox') return ['true','false'].includes(value) ? {checked:value === 'true'} : null;
    if (el.type === 'number' && !/^\d+$/.test(value)) return null;
    if (el.type === 'date') value = value.replace(/^(\d{2})\/(\d{2})\/(\d{4})$/, '$3-$2-$1');
    if (el.maxLength >= 0 && value.length > el.maxLength) return null;
    // Check the browser's own date, length, range, step and pattern rules without touching the draft.
    const probe = el.cloneNode(false);
    probe.value = value;
    return probe.value === value && probe.validity.valid ? {value} : null;
  }
  function applyFilters(page, path, entries, target, proposed) {
    const submit = entries.find(item => item.meta.kind === 'filter');
    if (!submit) return changed();
    const form = submit.el.form;
    const params = new URLSearchParams();
    for (const entry of entries) {
      if (!entry.meta.filter) continue;
      const value = entry.el === target.el ? proposed.value : entry.state;
      if (!value) continue;
      if (unsafe.test(value) || value.length > 240 || entry.options && !entry.options.some(o => o.value === value))
        return fail('Revise os filtros preenchidos antes de aplicar.');
      params.set(entry.name, value);
    }
    // Preserve existing, scoped selections without adding team names or sprint titles to the catalog.
    for (const name of page === 'agenda' ? ['uvis_id','equipe_id'] : page === 'kanban' ? ['sprint'] : []) {
      // The Kanban sprint selector lives outside the form in a separate details panel.
      const selected = Array.from(form.elements).find(el => el.name === name && el.type === 'select-one');
      if (selected?.value && selected.form === form && !selected.disabled) {
        if (!/^(?:\d+|sem|atual)$/.test(selected.value)) return changed();
        params.set(name, selected.value);
      }
    }
    // Unsupported filters may be personal or multi-valued. Don't submit them or silently discard them.
    const protectedNames = page === 'admin_dashboard'
      ? ['atencao','unidade','foco','bairro','protocolo','endereco'] : page === 'listar_clientes' ? ['doc','email','q'] : [];
    if (Array.from(form.elements).some(el => protectedNames.includes(el.name) && el.value))
      return fail('Há outros filtros preenchidos. Use o botão Filtrar para mantê-los.');
    return {ok:true, message:'Aplicando os filtros.', navigate:path + (params.size ? '?' + params : '')};
  }

  for (const root of document.querySelectorAll('[data-azul-help]')) {
    const {actionPage:page, chatKey, agentId} = root.dataset;
    if (!Object.hasOwn(pages,page) || !chatKey || agentId !== 'azul' || root.hasAttribute('data-portal-chat')) continue;
    const config = root.querySelector('[data-azul-navigation]');
    let paths;
    try { paths = JSON.parse(config?.textContent || '{}'); } catch (_) { continue; }
    if (!paths || paths[page] !== window.location.pathname || paths[page] !== root.dataset.page) continue;
    let generation = 0, opened = '', turn = new Map(), revoked = false;
    function clear() { turn.clear(); opened = ''; }
    function active() {
      return !revoked && root.isConnected && window.top === window && !document.hidden &&
        root.dataset.actionPage === page && root.dataset.chatKey === chatKey && root.dataset.agentId === 'azul' &&
        root.dataset.voiceCallOpen === '1' && root.azulVoice?.isActive() && window.location.pathname === paths[page] &&
        !document.querySelector('.modal.show, dialog[open], [role="dialog"][aria-modal="true"]');
    }
    function catalog() {
      clear();
      if (!active()) return [];
      opened = window.location.href;
      return describe(page, paths).map(entry => {
        const id = 'c' + ++generation;
        turn.set(id, entry);
        return {id, ...entry.meta, ...(entry.options ? {options:entry.meta.options.slice()} : {})};
      });
    }
    function execute(plan) {
      const entry = turn.get(plan?.id);
      const current = opened === window.location.href;
      const previous = Array.from(turn.values());
      clear();
      if (!entry || !current || !active() || (plan.apply !== undefined && plan.apply !== true)
          || Object.keys(plan).some(k => !['id','value','apply'].includes(k))) return changed();
      const entries = describe(page, paths);
      if (!sameEntry(entry, entries.find(e => e.el === entry.el))) return changed();
      const {el, meta} = entry;
      if (meta.kind === 'button' || meta.kind === 'filter') {
        if (plan.value !== undefined || plan.apply) return changed();
      } else if (plan.apply && !meta.filter) return changed();
      const proposed = meta.kind === 'button' || meta.kind === 'filter' ? null : valueFor(entry, plan.value);
      if (!proposed && !['button','filter'].includes(meta.kind)) return fail('Confira o valor ou escolha uma das opções disponíveis.');
      const control = el.type === 'radio' ? proposed.node : el;
      if (!reach(control) || !active() || !usable(control)) return fail('O controle está encoberto. Deixe-o visível e tente novamente.');
      if (meta.kind === 'button') {
        if (entry.navigate) return {ok:true, message:'Abrindo ' + meta.label + '.', navigate:entry.navigate};
        el.click();
        return {ok:true, message:'Acionei ' + meta.label + '.', ready:meta.expand && afterOpening(el)};
      }
      if (meta.kind === 'filter' || plan.apply && pages[page].search) {
        if (entries.length !== previous.length || previous.some((old,i) => !sameEntry(old, entries[i]))) return changed();
        return applyFilters(page, paths[page], entries, entry, proposed);
      }
      if (el.type === 'checkbox') control.checked = proposed.checked;
      else if (el.type === 'radio') control.checked = true;
      else control.value = proposed.value;
      control.dispatchEvent(new Event('input', {bubbles:true}));
      control.dispatchEvent(new Event('change', {bubbles:true}));
      return {ok:true, message:meta.filter ? 'Ajustei o filtro ' + meta.label + '.' : 'Atualizei o campo ' + meta.label + '. Nada foi enviado.'};
    }
    root.addEventListener('azul:access-changed', () => { revoked = true; clear(); });
    root.addEventListener('azul:close', clear);
    document.addEventListener('visibilitychange', () => { if (document.hidden) clear(); });
    window.addEventListener('pagehide', clear);
    root.azulActions = {catalog, execute, clear};
  }
})();
