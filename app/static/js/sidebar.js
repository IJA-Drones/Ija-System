/* Enhance only the destinations the server rendered for this account and central. */
(() => {
  'use strict';

  const groups = {
    operacao: ['Operação', 'briefcase'],
    campo: ['Rotina de campo', 'clipboard-check'],
    territorio: ['Território', 'globe'],
    vigilancia: ['Vigilância', 'shield-check'],
    equipes: ['Equipes', 'people'],
    frota: ['Frota', 'car-front'],
    materiais: ['Materiais', 'box-seam'],
    manutencao: ['Manutenção', 'tools'],
    financeiro: ['Financeiro', 'bank'],
    usuarios: ['Usuários', 'person-gear'],
    administracao: ['Administração', 'shield-check'],
    tecnologia: ['Tecnologia', 'terminal'],
    ajuda: ['Ajuda e suporte', 'question-circle'],
  };
  const outline = {
    dashboard: 'grid', agenda: 'calendar3', mapa_relatorio: 'map',
    consultar_endereco_geolocalizacao: 'bullseye', ortomosaicos: 'layers',
    painel_operacional: 'columns-gap', relatorios: 'bar-chart', notificacoes: 'bell',
    estoque_listar: 'box-seam', veiculos_menu: 'car-front', listar_equipamentos: 'gear',
    clientes_menu: 'buildings', configuracoes: 'gear', treinamentos: 'journal-bookmark',
  };

  const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .toLowerCase().replace(/\s+/g, ' ').trim();

  function shortcuts(data, eligible) {
    // Stored IDs confer no permissions. Recheck against the current page on every render.
    const visible = keys => [...new Set(keys)].filter(key => eligible.has(key));
    const favorites = visible(data.favoritos);
    const frequent = visible(data.frequentes).filter(key => !favorites.includes(key)).slice(0, 3);
    return { favorites, frequent };
  }

  const defaultLayout = () => ({ agrupar: true, mostrar_frequentes: false, ordem: [] });

  function orderedKeys(menu, order) {
    // The profile defines membership and the initial order. New destinations keep their relative order.
    return [...new Set([...order.filter(key => menu.has(key)), ...menu.keys()])];
  }

  function moveItem(menu, order, key, step) {
    const keys = orderedKeys(menu, order);
    const from = keys.indexOf(key);
    const to = from + step;
    if (from < 0 || to < 0 || to >= keys.length) return order;
    keys.splice(to, 0, ...keys.splice(from, 1));
    // Keep positions in the other layout and any temporarily unavailable destinations.
    const saved = [...new Set([...order, ...keys])];
    let i = 0;
    return saved.map(id => menu.has(id) ? keys[i++] : id);
  }

  function searchIndex(name, group) {
    const aliases = [];
    if (/histórico (?:de )?os/i.test(name)) aliases.push('ordens de serviço');
    if (name === 'Geolocalização') aliases.push('endereço coordenadas');
    if (name === 'Mapas') aliases.push('inteligência geográfica');
    return normalize([name, group, ...aliases].join(' '));
  }

  function matches(index, query) {
    return normalize(query).split(' ').every(word => index.includes(word));
  }

  function resultKeys(all, query, selected = null) {
    const term = normalize(query);
    const rank = key => {
      const label = normalize(all.get(key).label);
      if (term && label === term) return -2;
      if (term && label.startsWith(term)) return -1;
      return selected?.get(key) ?? Infinity;
    };
    return [...all.keys()].filter(key => matches(all.get(key).index, term)).sort((a, b) => {
      const left = rank(a), right = rank(b);
      if (left !== right) return left - right;
      return selected ? all.get(a).label.localeCompare(all.get(b).label, 'pt-BR') : 0;
    });
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function icon(name) {
    const node = element('i', 'bi bi-' + name);
    node.setAttribute('aria-hidden', 'true');
    return node;
  }

  function control(className, label) {
    const node = element('button', className);
    node.type = 'button';
    node.setAttribute('aria-label', label);
    node.title = label;
    return node;
  }

  function caption(el) {
    const copy = el.cloneNode(true);
    copy.querySelectorAll('.badge, .sidebar-count, .visually-hidden, i').forEach(child => child.remove());
    return copy.textContent.replace(/\s+/g, ' ').trim();
  }

  function init(root) {
    const $ = selector => root.querySelector(selector);
    const list = $(':scope > ul.nav');
    const tools = $('#sidebarTools');
    const toggle = document.getElementById('sidebarToggle');
    if (!list || !tools || !toggle || root.classList.contains('sidebar-ready')) return;
    const { sidebarContext: contexto, sidebarUser: user, sidebarUrl: endpoint, sidebarCsrf: csrf } = root.dataset;
    const cacheKey = 'ija.sidebar.v3:' + user + ':' + contexto;
    const all = new Map();
    const eligible = new Set();
    const byGroup = new Map();
    const entries = [...list.children].filter(item => item.matches('li.nav-item'));
    const home = list.querySelector('[data-menu-group="inicio"] a');
    const blocked = '[data-ti-allowed="false"], [hidden], .d-none, [aria-disabled="true"], .disabled';
    const desktop = window.matchMedia('(min-width: 992px)');
    const compact = () => desktop.matches && document.body.classList.contains('sidebar-collapsed');
    let editing = false;
    let saving = false;
    let reportTimer;
    let favorites = [];
    let frequent = [];
    let unavailable = [];
    let favoriteCount = '';
    let layout = defaultLayout();
    let activeKey;
    let remoteRevision = 0;

    // Discover before moving anything, including links inside closed Bootstrap submenus.
    for (const item of entries) {
      const groupName = item.dataset.menuGroup;
      const name = groupName === 'inicio' || Object.hasOwn(groups, groupName) ? groupName : 'original';
      const parent = item.querySelector(':scope > .nav-link-toggle');
      const parentLabel = parent ? caption(parent) : '';
      for (const link of item.querySelectorAll('a[data-menu-key],button[data-screen-guide-open]')) {
        const key = link.dataset.menuKey || 'guia-pratico';
        if (link.closest(blocked) || (link.href && link.origin !== location.origin) || all.has(key)) {
          link.closest('li').remove();
          continue;
        }
        const label = caption(link);
        const fullLabel = parentLabel && parentLabel !== label ? parentLabel + ' · ' + label : label;
        const group = groups[name]?.[0] || '';
        const index = searchIndex(fullLabel, group);
        const glyph = link.querySelector('.bi');
        if (glyph && outline[key] && !(key === 'dashboard' && label !== 'Dashboard')) {
          glyph.className = 'bi bi-' + outline[key] + ' me-2';
        }
        glyph?.setAttribute('aria-hidden', 'true');
        link.title = link.title || fullLabel;
        if (!link.hasAttribute('aria-label')) link.setAttribute('aria-label', fullLabel);
        const badge = link.querySelector('.badge');
        if (key === 'mapa_relatorio' && badge) {
          badge.className = 'badge sidebar-live';
          badge.removeAttribute('style');
        }
        all.set(key, { link, label: fullLabel, index, group, glyph });
        if (link.href && link.href !== home?.href) eligible.add(key);
        if (link.matches('.active,[aria-current="page"]') || link.pathname === location.pathname) {
          if (!activeKey || link.href === location.href || (link.pathname === location.pathname &&
              link.matches('.active,[aria-current="page"]'))) activeKey = key;
        }
      }
      if (!list.contains(item) || !item.querySelector('a, [data-screen-guide-open], .nav-link-disabled')) {
        item.remove();
        continue;
      }
      if (!byGroup.has(name)) byGroup.set(name, []);
      byGroup.get(name).push(item);
    }
    if (!all.size) return;

    root.prepend(tools.content.cloneNode(true));
    tools.remove();
    const normal = $('[data-sidebar-normal]');
    const scroll = $('.sidebar-scroll');
    const bottom = $('.sidebar-bottom');
    const field = $('#sidebarSearch');
    const clear = $('[data-sidebar-clear]');
    const results = $('#sidebarResults');
    const status = $('.sidebar-status');
    const pins = $('[data-sidebar-pins]');
    const favoriteList = $('[data-sidebar-favorites]');
    const frequentSection = $('[data-sidebar-frequent]');
    const active = all.get(activeKey)?.link;
    const previousMenu = root.querySelector('.sidebar-footer');
    if (previousMenu) bottom.prepend(previousMenu);
    normal.append(list);
    list.classList.add('sidebar-modules');
    const homeList = $('[data-sidebar-home]');
    const helpList = $('[data-sidebar-help]');
    const settings = $('.sidebar-settings');
    const customize = $('[data-sidebar-customize]');
    if (/Mac|iPhone|iPad/.test(navigator.platform)) $('.sidebar-search kbd').textContent = '⌘ K';

    function expanded(button, show) {
      button.setAttribute('aria-expanded', String(show));
      const panel = button.nextElementSibling;
      panel.classList.toggle('show', show);
      panel.hidden = !show;
    }

    function disclose(button, panel, open) {
      // Native disclosure also works when Bootstrap's optional JS hasn't loaded.
      button.removeAttribute('data-bs-toggle');
      button.classList.add('sidebar-disclosure');
      button.setAttribute('aria-controls', panel.id);
      button.setAttribute('aria-label', caption(button));
      button.title = caption(button);
      if (!button.querySelector('.chevron')) {
        const chevron = icon('chevron-down');
        chevron.classList.add('chevron');
        button.append(chevron);
      }
      expanded(button, open);
      button.addEventListener('click', () => {
        const show = compact() || panel.hidden;
        if (compact()) setOpen(true);
        if (show) {
          const level = button.parentElement.parentElement;
          level.querySelectorAll(':scope > li > .sidebar-disclosure').forEach(other => {
            if (other !== button) expanded(other, false);
          });
        }
        expanded(button, show);
        if (show && scroll.contains(button)) {
          const viewport = scroll.getBoundingClientRect();
          const overflow = panel.getBoundingClientRect().bottom - viewport.bottom + 8;
          if (overflow > 0) scroll.scrollTop += Math.min(overflow,
            Math.max(0, button.getBoundingClientRect().top - viewport.top));
        }
      });
    }

    list.querySelectorAll('.nav-link-toggle').forEach(button => {
      const panel = button.nextElementSibling;
      if (!panel?.classList.contains('collapse')) return;
      const isActive = !!active && panel.contains(active);
      button.classList.toggle('active', isActive);
      disclose(button, panel, isActive || panel.classList.contains('show'));
    });

    // Capture only the allowed, deduplicated top level, before grouping or sorting.
    const itemKey = item => item.querySelector(':scope > a')?.dataset.menuKey ||
      item.querySelector(':scope > .collapse')?.id || 'guia-pratico';
    const original = new Map([...list.children].map(item => [itemKey(item), item]));
    const grouped = new Map((byGroup.get('original') || []).map(item => ['grupo.' + itemKey(item), item]));
    const panels = new Map();
    for (const [name, [label, glyph]] of Object.entries(groups)) {
      const items = byGroup.get(name);
      if (!items) continue;
      // A single link or existing submenu needs no extra disclosure.
      if (items.length === 1 && name !== 'ajuda') {
        grouped.set('grupo.' + name, items[0]);
        continue;
      }
      const li = element('li', 'nav-item sidebar-group');
      const button = control('nav-link nav-link-toggle', label);
      button.append(icon(glyph), element('span', 'sidebar-label', label));
      const panel = element('ul', 'nav flex-column sidebar-children');
      panel.id = 'sidebar-group-' + name;
      if (name === 'territorio') {
        const order = ['mapa_relatorio', 'consultar_endereco_geolocalizacao', 'ortomosaicos'];
        const rank = item => order.indexOf(item.querySelector('a')?.dataset.menuKey);
        items.sort((a, b) => rank(a) - rank(b));
      }
      panel.append(...items);
      // Veículos and Alertas Limpeza share a single counter.
      const counted = panel.querySelector('[data-menu-key="veiculos_alertas_limpeza"] .badge, ' +
        '[data-menu-key="notificacoes"] .badge, [data-suporte-contador], [data-menu-key="piloto_caixa_entrada"] .badge');
      if (counted?.textContent.trim()) button.append(element('span', 'sidebar-count', counted.textContent.trim()));
      li.append(button, panel);
      const isCurrent = !!active && panel.contains(active);
      li.classList.toggle('sidebar-current', isCurrent);
      disclose(button, panel, isCurrent || !!panel.querySelector('.collapse.show'));
      panels.set(name, panel);
      if (name !== 'ajuda') grouped.set('grupo.' + name, li);
    }

    let displayed;
    function renderMenu() {
      const menu = layout.agrupar ? grouped : original;
      const order = orderedKeys(menu, layout.ordem);
      const signature = JSON.stringify([layout.agrupar, order]);
      if (displayed === signature) return;
      displayed = signature;
      homeList.replaceChildren();
      helpList.replaceChildren();
      if (layout.agrupar) {
        homeList.append(...(byGroup.get('inicio') || []));
        for (const [name, panel] of panels) panel.append(...byGroup.get(name));
        const help = panels.get('ajuda');
        if (help) helpList.append(help.parentElement);
      }
      list.replaceChildren(...order.map(key => menu.get(key)));
      $('.sidebar-modules-title').hidden = !layout.agrupar || !list.children.length;
    }

    renderMenu();
    if (active) {
      active.classList.add('active');
      active.setAttribute('aria-current', 'page');
    }

    function announce(message) {
      clearTimeout(reportTimer);
      status.textContent = message;
      reportTimer = setTimeout(() => { status.textContent = ''; }, 3800);
    }

    function updateStar(button, key) {
      const selected = favorites.includes(key);
      const action = (selected ? 'Remover dos favoritos' : 'Favoritar') + ' · ' + all.get(key).label;
      button.setAttribute('aria-pressed', String(selected));
      button.setAttribute('aria-label', action);
      button.title = action;
      button.querySelector('i').className = selected ? 'bi bi-star-fill' : 'bi bi-star';
    }

    function star(key, withLabel = false) {
      const button = control(withLabel ? 'nav-link sidebar-choice' : 'sidebar-icon-button sidebar-star', '');
      button.dataset.sidebarStar = key;
      if (withLabel) button.append(element('span', 'sidebar-label', all.get(key).label));
      button.append(icon('star'));
      updateStar(button, key);
      return button;
    }

    // Copies never carry IDs, event handlers or URLs from user preferences.
    function shortcut(key, search = false) {
      const { link, label, glyph, group } = all.get(key);
      const badge = link.querySelector('.badge');
      const item = element('li', 'nav-item sidebar-shortcut');
      const dest = element(link.href ? 'a' : 'button', 'nav-link');
      if (link.href) {
        dest.href = link.href;
      } else {
        dest.type = 'button';
        dest.addEventListener('click', () => link.click());
      }
      dest.dataset.shortcutKey = key;
      dest.title = label;
      dest.setAttribute('aria-label', label);
      if (key === activeKey) dest.classList.add('active');
      if (glyph) dest.append(glyph.cloneNode(true));
      const title = element('span', 'sidebar-label', label);
      if (search && group) title.append(element('small', '', group));
      dest.append(title);
      if (!search && badge) dest.append(element('span', 'badge' +
        (badge.classList.contains('sidebar-live') ? ' sidebar-live' : ''), badge.textContent.trim()));
      item.append(dest);
      if (search && eligible.has(key)) item.append(star(key));
      return item;
    }

    function renderShortcuts() {
      favoriteList.replaceChildren(...favorites.map(key => shortcut(key)));
      pins.hidden = !favorites.length;
      frequentSection.hidden = !layout.mostrar_frequentes || !frequent.length;
      frequentSection.querySelector('ul').replaceChildren(...frequent.map(key => shortcut(key)));
      root.querySelectorAll('[data-sidebar-star]').forEach(button =>
        updateStar(button, button.dataset.sidebarStar));
      if (editing) $('[data-sidebar-result-title]').textContent = 'Favoritos' + favoriteCount;
    }

    function showResults() {
      const query = field.value.trim();
      clear.hidden = !field.value;
      results.hidden = !editing && !query;
      normal.hidden = !results.hidden;
      bottom.hidden = !results.hidden;
      if (results.hidden) return;
      const found = [];
      const selected = editing ? new Map(favorites.map((key, index) => [key, index])) : null;
      for (const key of resultKeys(all, query, selected)) {
        if (editing && !eligible.has(key)) continue;
        if (editing) {
          const item = element('li', 'nav-item');
          item.append(star(key, true));
          found.push(item);
        } else found.push(shortcut(key, true));
      }
      // A change of profile can leave a saved slot without an authorized link.
      // Allow removal from the editor, without exposing a name, route or action to open it.
      if (editing && !query) {
        for (const key of unavailable) {
          const item = element('li', 'nav-item');
          const remove = control('nav-link sidebar-choice', 'Remover favorito indisponível');
          remove.append(element('span', 'sidebar-label', 'Favorito indisponível'), icon('x-lg'));
          remove.addEventListener('click', () => favorite(key, true));
          item.append(remove);
          found.push(item);
        }
      }
      $('[data-sidebar-result-title]').textContent = editing ?
        'Favoritos' + favoriteCount : 'Resultados (' + found.length + ')';
      $('[data-sidebar-done]').textContent = editing ? 'Concluir' : 'Voltar';
      results.querySelector('ul').replaceChildren(...found);
      $('.sidebar-empty').hidden = !!found.length;
      scroll.scrollTop = 0;
    }

    function resetSearch() {
      const target = editing ? $('.sidebar-customize [data-sidebar-edit]') : field;
      field.value = '';
      editing = false;
      showResults();
      target.focus({ preventScroll: true });
    }

    function applyPreferences(data) {
      if (!Array.isArray(data?.favoritos) || !Array.isArray(data?.frequentes)) return;
      ({ favorites, frequent } = shortcuts(data, eligible));
      if (Array.isArray(data.organizacao?.ordem)) layout = data.organizacao;
      if (data.limite_favoritos) {
        unavailable = data.favoritos.filter(key => !eligible.has(key));
        favoriteCount = ' (' + data.favoritos.length + '/' + data.limite_favoritos + ')';
      }
      renderMenu();
      renderShortcuts();
      try {
        sessionStorage.setItem(cacheKey, JSON.stringify({
          favoritos: favorites, frequentes: frequent, organizacao: layout,
        }));
      } catch (_) { /* Session storage is optional. */ }
    }

    async function preferences(payload) {
      const url = new URL(endpoint, location.origin);
      const options = { cache: 'no-store', mode: 'same-origin', headers: { Accept: 'application/json' } };
      if (payload) {
        options.method = 'POST';
        options.keepalive = true;
        options.headers['Content-Type'] = 'application/json';
        options.headers['X-CSRFToken'] = csrf;
        options.body = JSON.stringify({ contexto, ...payload });
      } else {
        url.searchParams.set('contexto', contexto);
      }
      const response = await fetch(url, options);
      if (!response.ok || response.redirected) {
        const error = new Error();
        if ([403, 409, 503].includes(response.status)) error.notice = (await response.json()).error;
        throw error;
      }
      return response.json();
    }

    async function refresh(record) {
      const revision = ++remoteRevision;
      try {
        const data = await preferences(record && eligible.has(activeKey) ? { acesso: activeKey } : null);
        if (revision === remoteRevision) applyPreferences(data);
      } catch (_) { /* An unavailable preference service must never disable navigation. */ }
    }

    async function favorite(key, removeUnavailable = false) {
      if (saving || !(removeUnavailable ? unavailable.includes(key) : eligible.has(key))) return;
      saving = true;
      remoteRevision++;
      root.setAttribute('aria-busy', 'true');
      try {
        const ativo = !removeUnavailable && !favorites.includes(key);
        applyPreferences(await preferences({ favorito: key, ativo }));
        if (removeUnavailable && editing) {
          showResults();
          field.focus();
        }
        announce(ativo ? 'Adicionado aos favoritos.' : 'Removido dos favoritos.');
      } catch (error) {
        announce(error.notice || 'Não foi possível salvar. Tente novamente.');
      } finally {
        saving = false;
        root.removeAttribute('aria-busy');
      }
    }

    // Order and grouping are a draft until Save. Esc and Cancel leave the account untouched.
    const groupSwitch = $('[data-sidebar-grouped]');
    const frequentSwitch = $('[data-sidebar-frequent-toggle]');
    const orderList = $('.sidebar-order');
    const settingsError = $('[data-sidebar-settings-error]');
    const save = $('[data-sidebar-save]');
    let draftOrder;

    function editOrder() {
      const menu = groupSwitch.checked ? grouped : original;
      const keys = orderedKeys(menu, draftOrder);
      orderList.replaceChildren(...keys.map((key, index) => {
        const link = menu.get(key).querySelector(':scope > .nav-link');
        const label = caption(link);
        const row = element('li');
        const glyph = link.querySelector('.bi');
        if (glyph) row.append(glyph.cloneNode(true));
        row.append(element('span', 'sidebar-label', label));
        for (const step of [-1, 1]) {
          const up = step < 0;
          const move = control('sidebar-icon-button', (up ? 'Subir' : 'Descer') + ' · ' + label);
          move.append(icon(up ? 'arrow-up' : 'arrow-down'));
          move.disabled = up ? index === 0 : index === keys.length - 1;
          move.addEventListener('click', () => {
            draftOrder = moveItem(menu, draftOrder, key, step);
            editOrder();
            const buttons = orderList.children[index + step].querySelectorAll('button');
            const next = buttons[up ? 0 : 1];
            (next.disabled ? buttons[up ? 1 : 0] : next).focus();
          });
          row.append(move);
        }
        return row;
      }));
    }

    function editLayout(value) {
      draftOrder = value.ordem;
      groupSwitch.checked = value.agrupar;
      frequentSwitch.checked = value.mostrar_frequentes;
      settingsError.hidden = true;
      editOrder();
    }

    customize.addEventListener('click', () => {
      editLayout(layout);
      settings.showModal();
      $('.sidebar-settings-body').scrollTop = 0;
    });
    groupSwitch.addEventListener('change', editOrder);
    $('[data-sidebar-restore]').addEventListener('click', () => editLayout(defaultLayout()));
    settings.querySelectorAll('[data-sidebar-cancel]').forEach(button =>
      button.addEventListener('click', () => settings.close()));
    settings.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
    save.addEventListener('click', async () => {
      if (saving) return;
      const organizacao = {
        agrupar: groupSwitch.checked, mostrar_frequentes: frequentSwitch.checked, ordem: draftOrder,
      };
      saving = true;
      remoteRevision++;
      settingsError.hidden = true;
      save.disabled = true;
      settings.querySelector('header').inert = true;
      $('.sidebar-settings-body').inert = true;
      settings.querySelector('footer [data-sidebar-cancel]').disabled = true;
      try {
        const data = await preferences({ organizacao });
        if (!data.organizacao) throw new Error();
        applyPreferences(data);
        settings.close();
        scroll.scrollTop = 0;
        announce('Menu atualizado.');
      } catch (error) {
        settingsError.textContent = error.notice || 'Não foi possível salvar. Tente novamente.';
        settingsError.hidden = false;
      } finally {
        saving = false;
        save.disabled = false;
        settings.querySelector('header').inert = false;
        $('.sidebar-settings-body').inert = false;
        settings.querySelector('footer [data-sidebar-cancel]').disabled = false;
      }
    });

    const canPersonalize = !!(eligible.size && endpoint && csrf);
    pins.hidden = true;
    $('.sidebar-customize').hidden = !canPersonalize;
    if (canPersonalize) {
      try {
        applyPreferences(JSON.parse(sessionStorage.getItem(cacheKey)));
      } catch (_) { /* No valid local cache. */ }
      const reloading = performance.getEntriesByType?.('navigation')[0]?.type === 'reload';
      refresh(!reloading);
      window.addEventListener('pageshow', event => { if (event.persisted) refresh(false); });
    } else eligible.clear();

    function sync() {
      const open = desktop.matches ? !compact() : document.body.classList.contains('sidebar-open');
      if (!desktop.matches && !open && settings.open) settings.close();
      toggle.setAttribute('aria-expanded', String(open));
      toggle.setAttribute('aria-label', open ? 'Recolher menu' : 'Abrir menu');
      root.inert = !desktop.matches && !open;
      field.disabled = compact();
    }

    function setOpen(open) {
      document.body.classList.toggle('sidebar-open', !desktop.matches && open);
      document.body.classList.toggle('sidebar-collapsed', desktop.matches && !open);
      if (!open && !results.hidden) resetSearch();
      sync();
      if (!desktop.matches) (open ? $('.sidebar-close') : toggle).focus({ preventScroll: true });
    }

    function focusSearch() {
      setOpen(true);
      field.focus();
    }

    toggle.addEventListener('click', () => setOpen(toggle.getAttribute('aria-expanded') !== 'true'));
    $('.sidebar-close').addEventListener('click', () => setOpen(false));
    $('[data-sidebar-search-button]').addEventListener('click', focusSearch);
    clear.addEventListener('click', () => {
      field.value = '';
      showResults();
      field.focus();
    });
    $('[data-sidebar-done]').addEventListener('click', resetSearch);
    field.addEventListener('input', showResults);
    field.addEventListener('keydown', event => {
      if (results.hidden) return;
      const first = results.querySelector('ul .nav-link');
      if (event.key === 'Enter' && field.value.trim() && !event.isComposing) first?.click();
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        first?.focus();
      }
    });
    root.addEventListener('click', event => {
      const edit = event.target.closest('[data-sidebar-edit]');
      const button = event.target.closest('[data-sidebar-star]');
      if (edit) {
        editing = true;
        field.value = '';
        showResults();
        focusSearch();
      }
      if (button) favorite(button.dataset.sidebarStar);
    });
    document.addEventListener('keydown', event => {
      if (event.defaultPrevented || document.querySelector('.modal.show, dialog[open], .swal2-container')) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        focusSearch();
      } else if (event.key === 'Escape') {
        if (!results.hidden) resetSearch();
        else if (!desktop.matches && !root.inert) setOpen(false);
      } else if (event.key === 'Tab' && !desktop.matches && !root.inert) {
        const available = [...root.querySelectorAll('a[href], button:not([disabled]), input:not([disabled])')]
          .filter(node => node.getClientRects().length);
        const first = available[0], last = available.at(-1);
        if ((event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last)) {
          event.preventDefault();
          (event.shiftKey ? last : first)?.focus();
        }
      }
    });
    desktop.addEventListener('change', () => {
      document.body.classList.remove('sidebar-collapsed', 'sidebar-open');
      sync();
    });
    // The guide and the existing mobile backdrop can also close this drawer.
    new MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ['class'] });
    root.classList.add('sidebar-ready');
    sync();
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { searchIndex, matches, shortcuts, resultKeys, defaultLayout, orderedKeys, moveItem };
  } else {
    const root = document.getElementById('appSidebar');
    if (root) init(root);
  }
})();
