(() => {
  'use strict';

  const canvas = document.querySelector('[data-aura]');
  const arrival = canvas?.closest('[data-login-arrival]');
  const ctx = canvas?.getContext('2d');
  if (!ctx) return;

  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  let assembling = Boolean(canvas.closest('[data-intro]')) && !reduce.matches;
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
  function createParticle(_, index) {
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
  }

  let particles;
  let width = 0;
  let height = 0;
  let density = 0;
  let frame = 0;
  let lastFrame = 0;
  let time = 0;
  let visible = Boolean(arrival) || !globalThis.IntersectionObserver;
  let cursor = null;

  function paint(seconds, motion) {
    particles ??= Array.from({ length: particleCount }, createParticle);
    const reach = clamp(Math.min(width, height) * .48, 50, 96);
    const reachSquared = reach * reach;
    const loopWidth = arrival ? Math.min(width * .92, height * 1.04, 510) : width;
    const loopHeight = arrival ? loopWidth / 1.73 : height;
    const spanX = loopWidth * .41;
    const spanY = loopHeight * .30;
    const tilt = loopHeight * .077;
    const centerY = height * .5 - (arrival ? loopHeight * .12 : 0);
    if (!motion || time >= 1.25) assembling = false;
    const launch = arrival ? clamp((time - .32) / .78, 0, 1) : 0;
    const ease = motion ? 1 - Math.exp(-6.6 * seconds) : 1;

    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.globalCompositeOperation = 'screen';

    for (const point of particles) {
      const phase = point.phase + time * point.speed;
      const horizontal = Math.sin(phase);
      const front = Math.cos(phase);
      // Double-angle identities keep the curve and tangent on the same phase.
      const vertical = 2 * horizontal * front;
      const tangentX = spanX * front;
      const tangentY = spanY * 2 * (2 * front * front - 1) - tilt * front;
      const tangentLength = Math.sqrt(tangentX * tangentX + tangentY * tangentY);
      // Project each grain from the cross-section of the flowing loop.
      const band = .075 + .046 * Math.abs(horizontal);
      const drift = Math.sin(time * .78 + point.wobble) * point.drift;
      const spread = loopHeight * (point.lane * band + drift);
      const z = front * .62 + point.layer * .29;
      let x = spanX * horizontal + spread * tangentY / tangentLength;
      let y = spanY * vertical - tilt * horizontal - spread * tangentX / tangentLength;
      let depth = z * .17;
      // Os grãos chegam por planos diferentes e convergem para a curva original.
      if (assembling) {
        const left = 1 - clamp(time / (1.04 + point.layer * .2), 0, 1);
        const cloud = left * left * (3 - 2 * left);
        const angle = point.wobble + cloud * 1.9;
        x += cloud * (Math.cos(angle) * loopWidth * .28 - x * .38);
        y += cloud * (Math.sin(angle) * loopHeight * .38 - y * .38);
        depth += cloud * point.layer * .44;
      } else if (arrival) {
        // A câmera atravessa o infinito após a autenticação.
        depth += launch * launch * (1.38 + point.layer * .35);
        if (depth >= .96) continue;
      }
      const perspective = 1 / (1 - depth);
      const baseX = width * .5 + x * perspective;
      const baseY = centerY + y * perspective - z * loopHeight * .065;
      if (cursor || point.lift) {
        const dx = cursor ? cursor.x - baseX : 0;
        const dy = cursor ? cursor.y - baseY : 0;
        const distanceSquared = dx * dx + dy * dy;
        const strength = cursor && distanceSquared < reachSquared
          ? (1 - Math.sqrt(distanceSquared) / reach) ** 1.3 : 0;
        const pull = strength * (.58 + z * .34) * pointerResponse * 1.35;
        // Affected grains still ease back after the pointer leaves.
        point.offsetX += ((dx - dy * .20) * pull - point.offsetX) * ease;
        point.offsetY += ((dy + dx * .20) * pull - point.offsetY) * ease;
        point.lift += (strength * pointerResponse - point.lift) * ease;
      }

      const px = baseX + point.offsetX;
      const py = baseY + point.offsetY;
      if (arrival && (px < 0 || px > width || py < 0 || py > height)) continue;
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
    if (!visible || document.hidden || !width || !height) {
      lastFrame = 0;
      return;
    }
    const motion = !reduce.matches;
    const seconds = lastFrame ? Math.min((now - lastFrame) / 1000, .05) : 0;
    if (motion) time += seconds;
    paint(seconds, motion);
    if (motion) {
      lastFrame = now;
      schedule();
    } else {
      lastFrame = 0;
    }
  }

  function schedule() {
    if (!visible || document.hidden || !width || !height) {
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      lastFrame = 0;
    } else if (!frame) {
      frame = requestAnimationFrame(animate);
    }
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    const nextDensity = Math.min(devicePixelRatio || 1, arrival ? 1 : 1.75);
    if (width === box.width && height === box.height && density === nextDensity) return;
    width = box.width;
    height = box.height;
    density = nextDensity;
    const pixelWidth = Math.round(width * density);
    const pixelHeight = Math.round(height * density);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    ctx.setTransform(density, 0, 0, density, 0, 0);
    if (!arrival) schedule();
  }

  if (arrival) {
    // The short-lived overlay does not install any persistent page listeners.
    const transition = arrival.getAnimations?.()[0];
    if (!transition || reduce.matches || document.hidden) {
      arrival.remove();
      return;
    }
    function finish() {
      if (frame) cancelAnimationFrame(frame);
      arrival.remove();
    }
    transition.finished.then(finish, finish);
    function flyThrough() {
      if (reduce.matches || document.hidden) return finish();
      time = (transition.currentTime || 0) / 1000;
      paint(0, true);
      frame = requestAnimationFrame(flyThrough);
    }
    resize();
    flyThrough();
    return;
  }

  function settle() {
    if (!cursor) return;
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
  reduce.addEventListener('change', () => {
    if (reduce.matches) assembling = false;
    cursor = null;
    schedule();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) cursor = null;
    schedule();
  });
  if (globalThis.IntersectionObserver) {
    new IntersectionObserver(([entry]) => {
      if (visible === entry.isIntersecting) return;
      visible = entry.isIntersecting;
      if (!visible) cursor = null;
      schedule();
    }).observe(canvas);
  }
  if (globalThis.ResizeObserver) {
    new ResizeObserver(resize).observe(canvas);
  } else {
    window.addEventListener('resize', resize);
    resize();
  }
})();
