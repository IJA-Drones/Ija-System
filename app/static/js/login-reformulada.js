(() => {
  'use strict';

  const root = document.getElementById('oceano-azul-login');
  if (!root) return;

  const password = root.querySelector('[data-password]');
  const visibilityButton = root.querySelector('[data-toggle-password]');
  visibilityButton.addEventListener('click', () => {
    const reveal = password.type === 'password';
    password.type = reveal ? 'text' : 'password';
    visibilityButton.setAttribute('aria-label', reveal ? 'Ocultar senha' : 'Mostrar senha');
    const icon = visibilityButton.querySelector('i');
    icon.classList.toggle('bi-eye', !reveal);
    icon.classList.toggle('bi-eye-slash', reveal);
  });

  const loginForm = root.querySelector('.oa-form');
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    loginForm.classList.remove('submitting');
    window.hideLoadingState?.(loginForm.querySelector('.oa-enter'));
  });

  const dialog = root.querySelector('.oa-dialog');
  root.querySelector('[data-info="sobre"]').addEventListener('click', () => dialog.showModal());
  dialog.querySelector('[data-close-dialog]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('toggle', ({ target }) => {
    if (target.matches('details[open]')) target.scrollIntoView({ block: 'nearest' });
  }, true);

  const chatForm = root.querySelector('[data-chat-form]');
  const chatInput = chatForm.querySelector('[data-chat-input]');
  const chatSend = chatForm.querySelector('[data-chat-send]');
  const chatAnswer = root.querySelector('[data-chat-answer]');
  const chatStatus = root.querySelector('[data-chat-status]');
  const chatClear = root.querySelector('[data-chat-clear]');
  let previousTopics = [];
  let currentRequest = null;
  chatSend.disabled = chatForm.dataset.tiAllowed === 'false';

  function clearConversation() {
    currentRequest?.abort();
    currentRequest = null;
    previousTopics = [];
    chatInput.value = '';
    chatAnswer.textContent = '';
    chatStatus.textContent = '';
    chatClear.hidden = true;
    chatSend.removeAttribute('aria-busy');
    chatSend.disabled = chatForm.dataset.tiAllowed === 'false';
  }
  chatClear.addEventListener('click', () => {
    clearConversation();
    chatInput.focus();
  });
  window.addEventListener('pagehide', clearConversation);

  chatForm.addEventListener('submit', async event => {
    event.preventDefault();
    const question = chatInput.value.trim();
    if (!question || chatSend.disabled) return;
    chatSend.disabled = true;
    chatSend.setAttribute('aria-busy', 'true');
    chatStatus.textContent = 'A Azul está respondendo…';
    chatClear.hidden = false;
    const controller = new AbortController();
    currentRequest = controller;
    const timeout = setTimeout(() => controller.abort(), 45000);
    const payload = { message: question };
    if (previousTopics.length) payload.previous_topics = previousTopics;
    try {
      const response = await fetch(chatForm.action, {
        method: 'POST',
        mode: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': chatForm.dataset.csrfToken },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      const data = await response.json().catch(() => null);
      if (currentRequest !== controller) return;
      chatAnswer.scrollTop = 0;
      if (response.ok && typeof data?.answer === 'string' && data.answer.trim()) {
        chatAnswer.textContent = data.answer;
        previousTopics = Array.isArray(data.topics) ? data.topics : [];
        chatStatus.textContent = data.mode === 'guia' ? 'Guia público da Azul' : '';
        if (chatInput.value.trim() === question) chatInput.value = '';
      } else {
        chatStatus.textContent = '';
        chatAnswer.textContent = data?.error || 'A Azul está indisponível no momento. Tente novamente em instantes.';
      }
    } catch {
      if (currentRequest !== controller) return;
      chatAnswer.scrollTop = 0;
      chatStatus.textContent = '';
      chatAnswer.textContent = 'A Azul não conseguiu responder agora. Tente novamente em instantes.';
    } finally {
      clearTimeout(timeout);
      if (currentRequest === controller) {
        currentRequest = null;
        chatSend.removeAttribute('aria-busy');
        chatSend.disabled = chatForm.dataset.tiAllowed === 'false';
      }
    }
  });
})();
