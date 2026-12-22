(() => {
  // Keep these bounds aligned with app/modules/chatbot/azul.py.
  const maxHistoryMessages = 12, maxHistoryChars = 18000, maxHistoryMessageChars = 3000;
  function boundedHistory(items) {
    const recent = items.slice(-maxHistoryMessages).map(item => ({
      role: item.role, content: item.content.slice(0, maxHistoryMessageChars)
    }));
    let length = recent.reduce((total, item) => total + item.content.length, 0);
    // Drop whole old exchanges, so a reply never loses its preceding question.
    while (recent.length && (length > maxHistoryChars || recent[0].role !== 'user')) {
      length -= recent.shift().content.length;
    }
    return recent;
  }
  // Render a small Markdown subset with DOM nodes; model text never becomes HTML.
  function renderAnswer(container, text) {
    if (!/(?:^|\n)\s*(?:\\?#{1,6}\s|\\?[-*•]\s|\d+\\?[.)]\s|```)|\*\*[^*]+\*\*|`[^`\n]+`/.test(text)) {
      container.textContent = text;
      return;
    }
    container.className = 'azul-rich-text';
    function inline(parent, value) {
      const pattern = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__)/g;
      let offset = 0;
      for (const match of value.matchAll(pattern)) {
        if (match.index > offset) {
          const span = document.createElement('span'); span.textContent = value.slice(offset, match.index); parent.append(span);
        }
        const code = match[0][0] === '`';
        const node = document.createElement(code ? 'code' : 'strong');
        node.textContent = match[0].slice(code ? 1 : 2, code ? -1 : -2);
        parent.append(node); offset = match.index + match[0].length;
      }
      if (offset < value.length) {
        const span = document.createElement('span'); span.textContent = value.slice(offset); parent.append(span);
      }
    }
    let list = null, paragraph = null, fence = null, codeLines = [];
    function flushCode() {
      const pre = document.createElement('pre'), code = document.createElement('code');
      code.textContent = codeLines.join('\n'); pre.append(code); container.append(pre);
      codeLines = []; fence = null;
    }
    for (const raw of text.replace(/\r\n?/g, '\n').split('\n')) {
      const line = raw.trim();
      if (/^```/.test(line)) {
        if (fence) flushCode(); else fence = true;
        list = paragraph = null; continue;
      }
      if (fence) { codeLines.push(raw); continue; }
      if (!line) { paragraph = null; continue; }
      const heading = line.match(/^\\?(#{1,6})\s+(.+?)(?:\s+#+)?$/);
      if (heading) {
        const title = document.createElement(heading[1].length <= 2 ? 'h3' : 'h4');
        inline(title, heading[2]); container.append(title); list = paragraph = null; continue;
      }
      const bullet = line.match(/^(?:\\?[-*•]|(\d+)\\?[.)])\s+(.+)$/);
      if (bullet) {
        const tag = bullet[1] ? 'ol' : 'ul';
        if (!list || list.tag !== tag) {
          const node = document.createElement(tag);
          if (bullet[1]) node.setAttribute('start', String(Number(bullet[1])));
          container.append(node); list = {tag, node};
        }
        const item = document.createElement('li'); inline(item, bullet[2]); list.node.append(item);
        paragraph = null; continue;
      }
      list = null;
      if (!paragraph) { paragraph = document.createElement('p'); container.append(paragraph); }
      else paragraph.append(document.createElement('br'));
      inline(paragraph, line);
    }
    if (fence) flushCode();
  }
  document.querySelectorAll('[data-azul-help]').forEach(root => {
    const agentName = root.dataset.agentName || 'Azul';
    const agentText = text => root.dataset.agentId === 'ija-fly' ? text.replace(/da (?:AZUL|Azul)/g, 'do IJA Fly').replace(/(?:a |A )?(?:AZUL|Azul)/g, 'IJA Fly') : text;
    if (root.dataset.initialized) return;
    root.dataset.initialized = '1';
    const isPage = root.dataset.view === 'page';
    const panel = root.querySelector('.azul-panel');
    const toggle = root.querySelector('[data-toggle]');
    const messages = root.querySelector('[data-messages]');
    const form = root.querySelector('form');
    const input = root.querySelector('textarea') || root.querySelector('input');
    const send = form.querySelector('button[type="submit"]') || form.querySelector('button');
    const stop = root.querySelector('[data-stop]');
    const counter = root.querySelector('[data-count]');
    const status = root.querySelector('[data-status]');
    const idleStatus = isPage ? agentText('A Azul responde com base nas permissões do seu perfil.') : root.dataset.export === '1' ? 'Orientações e relatórios. Downloads exigem confirmação.' : 'Orientações e atalhos. Nenhuma alteração pelo chat.';
    let history = [], pending = null, generation = 0;
    let threads = [], boardContext = null;
    let transcript = [], restoring = false, accessChanged = false;
    const storageBase = root.dataset.chatKey ? 'azul-chat:' + root.dataset.chatKey : null;
    const storageKey = storageBase ? storageBase + (root.dataset.agentId === 'ija-fly' ? ':ija-fly' : '') : null;
    // Keep only this login/access context in this tab's private chat storage.
    if (storageKey) {
      try {
        for (let index = sessionStorage.length - 1; index >= 0; index--) {
          const key = sessionStorage.key(index);
          if (key?.startsWith('azul-chat:') && key !== storageBase && key !== storageBase + ':ija-fly') sessionStorage.removeItem(key);
        }
      } catch (_) { /* Storage may be disabled. */ }
    }
    function updateView() {
      root.dataset.conversation = (accessChanged || transcript.some(item => item.role === 'user')) ? '1' : '0';
      root.dataset.pending = pending ? '1' : '0';
      const start = root.querySelector('[data-new]');
      if (start) start.disabled = !!pending || accessChanged;
      if (!isPage) return;
      if (stop) stop.hidden = !pending;
      if (counter) counter.textContent = `${input.value.length} / 1.500`;
    }
    function save() {
      updateView();
      if (!storageKey || restoring || accessChanged) return;
      try { sessionStorage.setItem(storageKey, JSON.stringify({transcript: transcript.slice(-40), history, threads, boardContext,
        opened: !panel.hidden, interrupted: !!pending, savedAt: Date.now()})); } catch (_) { /* Storage may be disabled. */ }
    }
    function renderLinks(bubble, items) {
      const links = document.createElement('div');
      links.className = 'azul-links';
      for (const item of (Array.isArray(items) ? items.slice(0,12) : [])) {
        if (!item || typeof item.label !== 'string' || typeof item.url !== 'string' || !item.url.startsWith('/') || item.url.startsWith('//') || item.url.includes('\\')) continue;
        const url = new URL(item.url, window.location.origin);
        if (url.origin !== window.location.origin) continue;
        const link = document.createElement('a');
        link.href = url.pathname + url.search;
        link.textContent = item.label;
        links.append(link);
      }
      if (links.children.length) bubble.append(links);
    }
    function renderPartnerPreview(bubble, preview) {
      if (!preview || !Array.isArray(preview.rows) || !preview.rows.length || preview.rows.length > 12 || typeof preview.token !== 'string') return;
      if (preview.list_url !== '/agro/parceiros' || preview.export_url !== '/agro/parceiros/exportar-pesquisa') return;
      const card = document.createElement('section'); card.className = 'azul-export';
      const title = document.createElement('strong'); title.textContent = 'Salvar parceiros ou exportar para Excel';
      const notice = document.createElement('p'); notice.textContent = 'Selecione as unidades. Ao salvar, entram como A abordar. Nome/cidade, telefone e WhatsApp são conferidos para evitar duplicados e preservar o acompanhamento.';
      card.append(title, notice);
      const choices = preview.rows.map((row, index) => {
        const label = document.createElement('label'); label.style.display = 'block';
        const check = document.createElement('input'); check.type = 'checkbox'; check.checked = true;
        const text = document.createElement('span'); text.textContent = ` ${row.name} — ${row.city}`;
        label.append(check, text); card.append(label); return {check,index};
      });
      const saveButton = document.createElement('button'); saveButton.type = 'button'; saveButton.textContent = 'Salvar selecionados no sistema';
      const exportButton = document.createElement('button'); exportButton.type = 'button'; exportButton.textContent = 'Baixar selecionados em Excel';
      const list = document.createElement('a'); list.href = preview.list_url; list.textContent = 'Acompanhar parceiros salvos';
      const feedback = document.createElement('p'); feedback.setAttribute('role','status');
      const canSave = preview.save_url === '/agro/parceiros/importar-pesquisa';
      if (canSave) card.append(saveButton);
      card.append(exportButton, list, feedback); bubble.append(card);
      let busy = false;
      async function act(exporting) {
        if (busy) return;
        const selected = choices.filter(c=>c.check.checked).map(c=>c.index);
        if (!selected.length) { feedback.textContent = 'Selecione pelo menos um parceiro.'; return; }
        busy = true; saveButton.disabled = exportButton.disabled = true;
        const version = generation;
        feedback.textContent = exporting ? 'Preparando Excel…' : 'Salvando parceiros…';
        try {
          const response = await fetch(exporting ? preview.export_url : preview.save_url, {
            method:'POST', headers:{'Content-Type':'application/json','X-CSRFToken':root.dataset.csrf},
            body:JSON.stringify({token:preview.token,selected})
          });
          if (version !== generation) return;
          if (response.status === 401 || response.status === 403) { invalidateAccess(); return; }
          if (!response.ok) throw new Error('Não foi possível concluir. A seleção pode ter expirado; atualize a lista ou faça uma nova pesquisa.');
          if (exporting) {
            if (!(response.headers.get('Content-Type')||'').startsWith('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')) throw new Error('Arquivo indisponível. Atualize a página.');
            const blob = await response.blob();
            if (version !== generation) return;
            const url = URL.createObjectURL(blob), link = document.createElement('a');
            link.href=url; link.download='parceiros-ija-fly.xlsx'; card.append(link); link.click(); link.remove();
            setTimeout(()=>URL.revokeObjectURL(url),60000);
            feedback.textContent='Excel gerado. Download iniciado.';
          } else {
            const result = await response.json();
            if (version !== generation) return;
            feedback.textContent = result.message || 'Parceiros salvos.';
          }
        } catch (error) { if (version === generation) feedback.textContent=error.message; }
        finally { busy=false; saveButton.disabled=exportButton.disabled=false; }
      }
      if (canSave) saveButton.addEventListener('click',()=>act(false));
      exportButton.addEventListener('click',()=>act(true));
    }
    function renderSources(bubble, mode, parts) {
        if (['saude', 'prospeccao'].includes(mode) && Array.isArray(parts)) {
          const sources = document.createElement('div'); sources.className = 'azul-links';
          const seen = new Set();
          for (const part of parts.slice(0,80)) {
            let url; try { url = new URL(part.url); } catch (_) { continue; }
            if (url.protocol !== 'https:' || url.username || url.password || seen.has(url.href)) continue;
            if (mode === 'saude' && !['gov.br','prefeitura.sp.gov.br','saude.sp.gov.br','fiocruz.br','info.dengue.mat.br','paho.org'].some(domain=>url.hostname===domain||url.hostname.endsWith('.'+domain))) continue;
            const link = document.createElement('a'); link.href = url.href; link.textContent = part.title || 'Fonte consultada';
            link.target = '_blank'; link.rel = 'noopener noreferrer'; sources.append(link); seen.add(url.href);
          }
          if (sources.children.length) bubble.append(sources);
        }
    }
    function validThread(data) {
      const valid = item => item && ['user','assistant'].includes(item.role) && typeof item.content === 'string' && item.content.length <= 24000;
      return data && Number.isFinite(data.savedAt) && Date.now() - data.savedAt < 86400000
        && Array.isArray(data.transcript) && data.transcript.every(valid)
        && Array.isArray(data.history) && data.history.every(valid);
    }
    function showThread(data) {
      restoring = true;
      messages.replaceChildren();
      transcript = data.transcript.slice(-40);
      history = boundedHistory(data.history);
      boardContext = data.boardContext || null;
      for (const item of transcript) {
        const bubble = append(item.content, item.role, item.mode);
        root.azulRenderBoard?.(bubble, item.kanban);
        renderLinks(bubble, item.links);
        renderSources(bubble, item.mode, item.parts);
        renderPartnerPreview(bubble, item.partner_preview);
      }
      restoring = false;
      updateView();
      if (data.interrupted) append('A navegação interrompeu a resposta anterior. Envie sua pergunta novamente.', 'assistant', 'faq');
      messages.scrollTop = messages.scrollHeight;
    }
    function switchThread(index) {
      if (accessChanged || pending) return;
      const next = index == null ? null : threads.splice(index, 1)[0];
      if (transcript.some(item => item.role === 'user')) {
        threads.unshift({transcript, history, boardContext, savedAt:Date.now()});
        threads = threads.slice(0, 6);
        while (JSON.stringify(threads).length > 500000) threads.pop();
      }
      root.azulCompanion?.clear();
      input.value = '';
      input.dispatchEvent(new Event('input'));
      showThread(next || {transcript:[], history:[]});
      root.azulHistory?.(threads, switchThread);
      save();
      input.focus();
    }
    function restore() {
      if (!storageKey) return false;
      try {
        const raw = sessionStorage.getItem(storageKey);
        if (!raw || raw.length > 1500000) return false;
        const data = JSON.parse(raw);
        if (!validThread(data)) return false;
        threads = Array.isArray(data.threads) ? data.threads.filter(validThread).slice(0,6) : [];
        if (!data.transcript.length && !threads.length) return false;
        root.azulHistory?.(threads, switchThread);
        panel.hidden = isPage ? false : !data.opened;
        toggle?.setAttribute('aria-expanded', String(!panel.hidden));
        showThread(data);
        save();
        return true;
      } catch (_) { restoring = false; return false; }
    }
    function positionAnswer(bubble) {
      messages.scrollTop = messages.scrollHeight;
      if (bubble.dataset.formatted === '1' && bubble.getBoundingClientRect && messages.getBoundingClientRect) {
        messages.scrollTop += bubble.getBoundingClientRect().top - messages.getBoundingClientRect().top - 16;
      }
    }
    function append(text, role, mode) {
      const bubble = document.createElement('div');
      bubble.className = `azul-message azul-${role}`;
      if (role === 'assistant') {
        const label = document.createElement('small');
        label.textContent = mode === 'faq' ? agentText('AZUL · GUIA LOCAL') : mode === 'error' ? agentText('AZUL · NÃO CONCLUÍDO') : agentText('AZUL');
        bubble.append(label);
      }
      const content = document.createElement('div');
      if (role === 'assistant') renderAnswer(content, text); else content.textContent = text;
      bubble.append(content);
      if (content.className === 'azul-rich-text') bubble.dataset.formatted = '1';
      if (isPage && role === 'assistant') {
        const copy = document.createElement('button');
        copy.type = 'button';
        copy.className = 'azul-copy';
        copy.textContent = 'Copiar resposta';
        copy.addEventListener('click', async () => {
          try {
            await navigator.clipboard.writeText(text);
            copy.textContent = 'Copiado';
          } catch (_) {
            status.textContent = 'Não foi possível copiar. Selecione o texto da resposta para copiar.';
          }
        });
        bubble.append(copy);
      }
      messages.append(bubble);
      positionAnswer(bubble);
      if (!restoring) {
        transcript.push({content:text, role, mode});
        transcript = transcript.slice(-40);
        save();
      }
      return bubble;
    }
    function welcome() {
      if (isPage || root.dataset.dock) { updateView(); return; }
      append(root.dataset.agentWelcome || agentText('Olá! Sou a AZUL.\nPosso ajudar com o sistema, saúde, dengue e dados epidemiológicos. Os recursos do sistema seguem o seu acesso.\n\nPor onde começamos?'), 'assistant');
    }
    function open(value) {
      if (isPage) return;
      if (!value) root.azulCompanion?.stop();
      panel.hidden = !value;
      root.azulDock?.update();
      toggle.setAttribute('aria-expanded', String(value));
      save();
      if (value) input.focus(); else toggle.focus();
    }
    function reset() {
      if (accessChanged) return;
      root.azulCompanion?.clear();
      generation++;
      if (pending) pending.abort();
      pending = null;
      history = [];
      transcript = [];
      threads = [];
      boardContext = null;
      root.azulHistory?.(threads, switchThread);
      input.value = '';
      try { if (storageKey) sessionStorage.removeItem(storageKey); } catch (_) {}
      send.disabled = false;
      messages.replaceChildren();
      status.textContent = idleStatus;
      root.querySelector('[data-profile]').textContent = '';
      welcome();
      input.focus();
    }
    function renderExport(bubble, preview) {
      const card = document.createElement('section');
      card.className = 'azul-export';
      const title = document.createElement('strong');
      title.textContent = `${preview.title} · ${preview.format === 'excel' ? 'Excel' : 'PDF'}`;
      card.append(title);
      const summary = document.createElement('p');
      summary.textContent = `${preview.total} registros\n` + Object.entries(preview.filters).map(([label, value]) => `${label}: ${value}`).join('\n');
      card.append(summary);
      const columns = document.createElement('p');
      columns.textContent = 'Campos: ' + preview.columns.join(', ');
      card.append(columns);
      const notice = document.createElement('p');
      notice.textContent = preview.notice;
      card.append(notice);
      const confirm = document.createElement('button');
      confirm.type = 'button';
      confirm.textContent = 'Confirmar e baixar';
      const cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.textContent = 'Cancelar';
      const feedback = document.createElement('p');
      feedback.setAttribute('role', 'status');
      let downloadController = null;
      cancel.addEventListener('click', () => {
        if (downloadController) downloadController.abort();
        card.replaceChildren();
        card.textContent = 'Geração cancelada.';
      });
      confirm.addEventListener('click', async () => {
        if (downloadController) return;
        // Only the application-owned endpoint is accepted, never a model URL.
        if (preview.url !== '/api/azul/exportar') return;
        const version = generation;
        downloadController = new AbortController();
        confirm.disabled = true;
        feedback.textContent = 'Gerando arquivo…';
        const timer = setTimeout(() => downloadController.abort(), 90000);
        try {
          const response = await fetch(preview.url, {
            method: 'POST', signal: downloadController.signal,
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf},
            body: JSON.stringify({token: preview.token, confirm: true})
          });
          if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            if (response.status === 401 || response.status === 403 || error.code === 'access_changed') {
              invalidateAccess();
              return;
            }
            throw new Error(error.error || 'Não foi possível gerar o arquivo. Confira seu acesso e peça uma nova prévia.');
          }
          const expected = preview.format === 'excel' ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' : 'application/pdf';
          if (!(response.headers.get('Content-Type') || '').startsWith(expected)) throw new Error('Sessão expirada ou arquivo indisponível. Atualize a página.');
          const blob = await response.blob();
          if (version !== generation || downloadController.signal.aborted) return;
          const url = URL.createObjectURL(blob);
          const link = document.createElement('a');
          link.href = url;
          link.download = preview.format === 'excel' ? 'azul-relatorio.xlsx' : 'azul-relatorio.pdf';
          card.append(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(url), 60000);
          feedback.textContent = 'Arquivo gerado. Download iniciado.';
        } catch (error) {
          if (version === generation) feedback.textContent = error.name === 'AbortError' ? 'Geração interrompida. Tente novamente.' : error.message;
        } finally {
          clearTimeout(timer);
          downloadController = null;
          confirm.disabled = false;
        }
      });
      card.append(confirm, cancel, feedback);
      bubble.append(card);
    }
    function invalidateAccess() {
      root.azulCompanion?.clear();
      generation++;
      if (pending) pending.abort();
      pending = null;
      accessChanged = true;
      history = [];
      transcript = [];
      threads = [];
      boardContext = null;
      root.azulHistory?.(threads, switchThread);
      input.value = '';
      input.disabled = true;
      send.disabled = true;
      try { if (storageBase) { sessionStorage.removeItem(storageBase); sessionStorage.removeItem(storageBase + ':ija-fly'); } } catch (_) {}
      messages.replaceChildren();
      root.querySelector('[data-profile]').textContent = '';
      root.querySelectorAll('[data-question], [data-clear], [data-guide-open]').forEach(button => { button.disabled = true; });
      const bubble = append('Seu acesso ou sessão mudou. Recarregue a página para continuar com as permissões atuais.', 'assistant', 'faq');
      const reload = document.createElement('button');
      reload.type = 'button';
      reload.className = 'azul-reload';
      reload.textContent = 'Recarregar página';
      reload.addEventListener('click', () => window.location.reload());
      bubble.append(reload);
      status.textContent = 'Conversa encerrada para atualizar seu acesso.';
      updateView();
    }
    async function ask(text, intent, options = {}) {
      text = text.trim();
      if (!text || pending || accessChanged || text.length > 1500) return;
      if (!options.voice) root.azulVoice?.stop();
      root.azulCompanion?.closeGuide();
      root.azulCompanion?.stopVoice();
      open(true);
      append(text, 'user');
      input.value = '';
      send.disabled = true;
      const controller = new AbortController();
      pending = controller;
      root.azulCompanion?.thinking(true);
      save();
      const version = generation;
      const researching = root.dataset.agentId === 'ija-fly' && /cooperativ|agropecu|parceir|prospec|aprofunde|priorize|mais resultados/i.test(text);
      status.textContent = researching ? 'IJA Fly está pesquisando e conferindo parceiros. Uma busca ampla pode levar cerca de 90 segundos…' : agentText('A Azul está preparando sua resposta…');
      const timer = setTimeout(() => controller.abort(), root.dataset.agentId === 'ija-fly' ? 130000 : 40000);
      try {
        const response = await fetch(root.dataset.url, {
          method: 'POST', signal: controller.signal,
          headers: {'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf,'X-Azul-Conversation':root.dataset.conversationId || ''},
          body: JSON.stringify({message: text, history: intent === 'start_report' ? [] : history, page: root.dataset.page, intent, chat_key: root.dataset.chatKey,
            ...(boardContext && !intent ? {kanban_context: boardContext} : {}),
            ...(options.voice ? {voice:true} : {})})
        });
        const data = await response.json().catch(() => ({}));
        if (version !== generation) return;
        if (response.status === 401 || response.status === 403 || data.code === 'access_changed') {
          invalidateAccess();
          return;
        }
        if (!response.ok || !data.answer) throw new Error(data.answer || data.error || 'Sua sessão pode ter expirado. Atualize a página e tente novamente.');
        const bubble = append(data.answer, 'assistant', data.mode);
        const entry = transcript[transcript.length - 1];
        boardContext = data.mode === 'kanban' ? data.kanban_context || null : null;
        if (data.mode === 'kanban' && data.kanban) {
          entry.kanban = data.kanban;
          root.azulRenderBoard?.(bubble, entry.kanban);
        }
        if (data.export_preview) {
          renderExport(bubble, data.export_preview);
          // Confirmation tokens are deliberately not persisted or replayed.
          entry.content += '\n\nPrévia de relatório: para baixar após trocar de tela, peça uma nova prévia.';
        } else {
          entry.links = Array.isArray(data.links) ? data.links.slice(0,12) : [];
          renderLinks(bubble, entry.links);
          entry.links = entry.links.filter(link => typeof link?.url === 'string' && !link.url.includes('rascunho='));
        }
        entry.parts = Array.isArray(data.parts) ? data.parts.filter(part => part && typeof part.url === 'string').slice(0,80) : [];
        renderSources(bubble, data.mode, entry.parts);
        entry.partner_preview = data.partner_preview || null;
        renderPartnerPreview(bubble, entry.partner_preview);
        const speechButton = root.azulCompanion?.attachSpeech(bubble, data.speech);
        root.querySelector('[data-profile]').textContent = data.profile ? `· ${data.profile}` : '';
        history = data.mode === 'kanban' ? [] : boundedHistory([...(intent === 'start_report' ? [] : history), {role:'user', content:text}, {role:'assistant', content:data.answer}]);
        positionAnswer(bubble);
        root.dispatchEvent(new CustomEvent('azul:reply',{detail:{speechButton,mode:data.mode}}));
      } catch (error) {
        if (version === generation) append(error.name === 'AbortError' ? 'A resposta demorou mais que o esperado. Tente novamente.' : error.message, 'assistant', 'error');
        if (version === generation) root.dispatchEvent(new CustomEvent('azul:reply-error'));
      } finally {
        clearTimeout(timer);
        if (version === generation) {
          pending = null;
          root.azulCompanion?.thinking(false);
          send.disabled = false;
          status.textContent = idleStatus;
          save();
          if (!panel.hidden) input.focus();
        }
      }
    }
    root.addEventListener('azul:open', () => open(true));
    root.addEventListener('azul:close', () => open(false));
    root.addEventListener('azul:ask', event => ask(event.detail?.message || '', event.detail?.intent, {voice:event.detail?.voice === true}));
    root.addEventListener('azul:interrupt', () => {
      if (!pending) return;
      generation++; pending.abort(); pending = null; send.disabled = false;
      root.azulCompanion?.thinking(false); status.textContent = idleStatus; save();
    });
    root.addEventListener('azul:access-changed', invalidateAccess);
    toggle?.addEventListener('click', () => { open(panel.hidden); if (!panel.hidden) root.azulCompanion?.react(); });
    stop?.addEventListener('click', () => {
      if (!pending) return;
      generation++;
      pending.abort();
      pending = null;
      root.azulCompanion?.thinking(false);
      send.disabled = false;
      append('Resposta interrompida. Você pode enviar outra pergunta.', 'assistant', 'faq');
      status.textContent = idleStatus;
      save();
      input.focus();
    });
    if (isPage) {
      input.addEventListener('input', updateView);
      input.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          ask(input.value);
        }
      });
    }
    root.querySelector('[data-close]')?.addEventListener('click', () => open(false));
    root.querySelector('[data-clear]').addEventListener('click', reset);
    root.addEventListener('keydown', event => { if (!isPage && event.key === 'Escape' && !panel.hidden) open(false); });
    form.addEventListener('submit', event => { event.preventDefault(); ask(input.value); });
    root.querySelectorAll('[data-question]').forEach(button => button.addEventListener('click', () => {
      button.closest?.('details')?.removeAttribute('open'); ask(button.dataset.question, button.dataset.intent);
    }));
    root.querySelector('[data-new]')?.addEventListener('click', () => switchThread());
    if (!restore()) { welcome(); root.azulHistory?.(threads, switchThread); }
    root.azulDock?.start(toggle);
  });
})();
