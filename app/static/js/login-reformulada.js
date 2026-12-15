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

  const dialog = root.querySelector('.oa-dialog');
  root.querySelector('[data-info="sobre"]').addEventListener('click', () => dialog.showModal());
  dialog.querySelector('[data-close-dialog]').addEventListener('click', () => dialog.close());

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

  const canvas = root.querySelector('[data-aura]');
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const pointerResponse = .90;
  const tau = 2 * Math.PI;
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

  function particleColor(core, glow) {
    const halo = document.createElement('canvas');
    halo.width = halo.height = 32;
    const paintHalo = halo.getContext('2d');
    const gradient = paintHalo.createRadialGradient(16, 16, 0, 16, 16, 16);
    gradient.addColorStop(0, glow + 'd8');
    gradient.addColorStop(.27, glow + '5e');
    gradient.addColorStop(.65, glow + '19');
    gradient.addColorStop(1, glow + '00');
    paintHalo.fillStyle = gradient;
    paintHalo.fillRect(0, 0, 32, 32);
    return { core, halo };
  }

  const teal = particleColor('#72fff0', '#18e2f5');
  const blue = particleColor('#7ccaff', '#317fff');
  const pearl = particleColor('#efffff', '#66ddff');
  const particleCount = 1840;
  const particles = Array.from({ length: particleCount }, (_, index) => {
    const section = Math.random() * tau;
    const sectionRadius = Math.sqrt(Math.random());
    const bright = Math.random() ** 4;
    return {
      phase: (index + Math.random()) * tau / particleCount,
      speed: .16 + Math.random() * .12,
      lane: Math.cos(section) * sectionRadius,
      layer: Math.sin(section) * sectionRadius,
      wobble: Math.random() * tau,
      drift: .008 + Math.random() * .024,
      size: .43 + bright * .90 + Math.random() * .20,
      opacity: .52 + bright * .48,
      tint: (Math.random() - .5) * .78,
      highlight: bright > .55 && Math.random() > .44,
      offsetX: 0,
      offsetY: 0,
      lift: 0,
    };
  });

  let width = 0;
  let height = 0;
  let frame = 0;
  let lastFrame = 0;
  let time = 0;
  let visible = true;
  let cursor = null;

  function paint(seconds, motion) {
    if (!width || !height) return;
    const reach = clamp(Math.min(width, height) * .48, 50, 96);
    const spanX = width * .41;
    const spanY = height * .30;
    const tilt = height * .077;
    const ease = motion ? 1 - Math.exp(-6.6 * seconds) : 1;

    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.globalCompositeOperation = 'screen';

    for (const point of particles) {
      const phase = point.phase + time * point.speed;
      const horizontal = Math.sin(phase);
      const vertical = Math.sin(phase * 2);
      const front = Math.cos(phase);
      const tangentX = spanX * front;
      const tangentY = spanY * 2 * Math.cos(phase * 2) - tilt * front;
      const tangentLength = Math.hypot(tangentX, tangentY);
      // Project each grain from the cross-section of the flowing loop.
      const band = .075 + .046 * Math.abs(horizontal);
      const drift = Math.sin(time * .78 + point.wobble) * point.drift;
      const spread = height * (point.lane * band + drift);
      const z = front * .62 + point.layer * .29;
      const perspective = 1 / (1 - z * .17);
      const baseX = width * .5 + (spanX * horizontal + spread * tangentY / tangentLength) * perspective;
      const baseY = height * .5 + (spanY * vertical - tilt * horizontal - spread * tangentX / tangentLength) * perspective - z * height * .065;
      const depth = .58 + z * .34;
      const dx = cursor ? cursor.x - baseX : 0;
      const dy = cursor ? cursor.y - baseY : 0;
      const strength = cursor ? Math.max(0, 1 - Math.hypot(dx, dy) / reach) ** 1.3 : 0;
      const pull = strength * depth * pointerResponse * 1.35;
      // The nearby grains travel with the pointer and ease back into their own drift.
      point.offsetX += ((dx - dy * .20) * pull - point.offsetX) * ease;
      point.offsetY += ((dy + dx * .20) * pull - point.offsetY) * ease;
      point.lift += (strength * pointerResponse - point.lift) * ease;

      const px = baseX + point.offsetX;
      const py = baseY + point.offsetY;
      const color = point.highlight ? pearl : horizontal + point.tint < 0 ? teal : blue;
      const pulse = .86 + .14 * Math.sin(time * (1.05 + point.speed) + point.wobble);
      const edge = clamp(Math.min(px / width, 1 - px / width, py / height, 1 - py / height) * 9, 0, 1);
      const radius = point.size * perspective * (1 + point.lift * .26);
      // The rear pass darkens under the front pass where the loops cross.
      const crossing = Math.max(0, 1 - Math.abs(horizontal) / .42);
      const shadow = 1 - crossing * Math.max(0, -front) * .63;
      const light = clamp(.77 + z * .32 + point.layer * .16, .36, 1.1);
      const alpha = Math.min(1, point.opacity * pulse * light * shadow + point.lift * .19) * edge;

      if (radius > .77 && alpha > .20) {
        const glow = radius * 5.1;
        ctx.globalAlpha = alpha * .74;
        ctx.drawImage(color.halo, px - glow, py - glow, glow * 2, glow * 2);
      }

      ctx.globalAlpha = alpha;
      ctx.fillStyle = color.core;
      ctx.beginPath();
      ctx.arc(px, py, radius, 0, tau);
      ctx.fill();
    }
    ctx.restore();
  }

  function animate(now) {
    frame = 0;
    const motion = !reduce.matches;
    const seconds = lastFrame ? Math.min((now - lastFrame) / 1000, .05) : 0;
    if (motion) time += seconds;
    paint(seconds, motion);
    if (motion && visible && !document.hidden) {
      lastFrame = now;
      schedule();
    } else {
      lastFrame = 0;
    }
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(animate);
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    const density = Math.min(devicePixelRatio || 1, 1.75);
    width = box.width;
    height = box.height;
    canvas.width = Math.round(width * density);
    canvas.height = Math.round(height * density);
    ctx.setTransform(density, 0, 0, density, 0, 0);
    schedule();
  }

  function settle() {
    cursor = null;
    schedule();
  }

  canvas.addEventListener('pointermove', event => {
    if (reduce.matches || event.pointerType === 'touch') return;
    const box = canvas.getBoundingClientRect();
    cursor = { x: event.clientX - box.left, y: event.clientY - box.top };
    schedule();
  }, { passive: true });
  canvas.addEventListener('pointerleave', settle);
  canvas.addEventListener('pointercancel', settle);
  reduce.addEventListener('change', settle);
  document.addEventListener('visibilitychange', () => {
    lastFrame = 0;
    if (!document.hidden) schedule();
  });
  if (globalThis.IntersectionObserver) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      lastFrame = 0;
      if (visible) schedule();
      else settle();
    }).observe(canvas);
  }
  new ResizeObserver(resize).observe(canvas);
  resize();
})();
