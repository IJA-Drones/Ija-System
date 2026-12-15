// The near edge plots the hourly totals. Depth repeats the same profile.
(() => {
  const root = document.getElementById('devWave');
  if (!root) return;

  const field = root.querySelector('.dev-wave-field');
  const canvas = root.querySelector('canvas');
  const context = canvas.getContext('2d');
  const track = document.getElementById('devFailureTimeline');
  const reading = document.getElementById('devWaveReading');
  const empty = document.getElementById('devTimelineEmpty');
  let samples = [];
  let maximum = 0;
  let selected = -1;
  let inspecting = false;
  let frame = 0;

  function draw() {
    frame = 0;
    if (!context) return;
    const bounds = field.getBoundingClientRect();
    const plot = track.getBoundingClientRect();
    const width = bounds.width;
    const height = bounds.height;
    if (!width || !height) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const pixelsWide = Math.round(width * ratio);
    const pixelsHigh = Math.round(height * ratio);
    if (canvas.width !== pixelsWide || canvas.height !== pixelsHigh) {
      canvas.width = pixelsWide;
      canvas.height = pixelsHigh;
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    if (!samples.length) return;

    const step = plot.width / samples.length;
    const start = plot.left - bounds.left + step / 2;
    const end = start + step * (samples.length - 1);
    const floor = plot.bottom - bounds.top;
    const depthX = Math.max(0, width - end - 4);
    const depthY = maximum ? Math.min(32, plot.top - bounds.top) : plot.height * .52;
    const scale = plot.height / (maximum || 1);
    const subdivisions = 8;
    const heights = [samples[0].total * scale];
    for (let i = 1; i < samples.length; i++) {
      const previous = samples[i - 1].total;
      const delta = samples[i].total - previous;
      for (let j = 1; j <= subdivisions; j++) {
        const t = j / subdivisions;
        // Interpolate between adjacent observations without overshooting either count.
        heights.push((previous + delta * t * t * (3 - 2 * t)) * scale);
      }
    }

    function xAt(i, depth) { return start + i * step / subdivisions + depthX * depth; }
    function yAt(i, depth) { return floor - depthY * depth - heights[i] * (1 - .22 * depth); }
    function ridge(path, depth, reverse = false) {
      for (let k = 0; k < heights.length; k++) {
        const i = reverse ? heights.length - 1 - k : k;
        path.lineTo(xAt(i, depth), yAt(i, depth));
      }
    }
    function line(x1, y1, x2, y2) {
      context.beginPath();
      context.moveTo(x1, y1);
      context.lineTo(x2, y2);
      context.stroke();
    }

    context.lineWidth = 1;
    context.strokeStyle = 'rgba(133, 191, 213, .19)';
    context.setLineDash([2, 5]);
    for (let i = 0; i <= (maximum ? 3 : 0); i++) {
      const y = floor - plot.height * i / 3;
      line(start, y, end, y);
    }
    context.setLineDash([]);

    const surface = context.createLinearGradient(0, floor - plot.height, 0, floor);
    surface.addColorStop(0, '#4ce0cb');
    surface.addColorStop(.5, '#168aa7');
    surface.addColorStop(1, '#16476f');
    const sheet = new Path2D();
    ridge(sheet, 0);
    ridge(sheet, 1, true);
    sheet.closePath();
    context.fillStyle = surface;
    context.fill(sheet);

    // Longitudinal contours and cross-sections give one series a wireframe surface.
    context.lineWidth = .8;
    for (let z = 15; z >= 0; z--) {
      const depth = z / 15;
      const path = new Path2D();
      ridge(path, depth);
      context.strokeStyle = 'rgba(114, 239, 235, ' + (.45 - depth * .18) + ')';
      context.stroke(path);
    }
    context.strokeStyle = 'rgba(149, 245, 242, .38)';
    for (let i = 0; i < heights.length; i += 2) {
      line(xAt(i, 0), yAt(i, 0), xAt(i, 1), yAt(i, 1));
    }

    const front = new Path2D();
    ridge(front, 0);
    const face = new Path2D(front);
    face.lineTo(end, floor);
    face.lineTo(start, floor);
    face.closePath();
    const ink = context.createLinearGradient(0, floor - plot.height, 0, floor);
    ink.addColorStop(0, '#199ca3');
    ink.addColorStop(.6, '#114f79');
    ink.addColorStop(1, '#112e50');
    context.fillStyle = ink;
    context.fill(face);
    context.save();
    context.clip(face);
    context.strokeStyle = 'rgba(101, 218, 231, .16)';
    for (let i = 0; i < heights.length; i += 2) {
      line(xAt(i, 0), floor - plot.height, xAt(i, 0), floor);
    }
    context.restore();
    context.save();
    context.strokeStyle = '#89fff0';
    context.lineWidth = 2;
    context.lineJoin = 'round';
    context.shadowColor = '#50c9cb';
    context.shadowBlur = 3;
    context.stroke(front);
    context.restore();

    if (selected >= 0 && (maximum > 0 || inspecting)) {
      const i = selected * subdivisions;
      const x = xAt(i, 0), y = yAt(i, 0);
      // Light the cross-section at the selected hour, including its position on the time axis.
      const backX = xAt(i, 1), backY = yAt(i, 1);
      context.strokeStyle = '#a2fae8';
      context.lineWidth = 1.4;
      line(x, y, backX, backY);
      const highlight = context.createLinearGradient(0, y - 1, 0, floor + 1);
      highlight.addColorStop(0, 'rgba(149, 255, 230, .42)');
      highlight.addColorStop(1, 'rgba(107, 228, 227, .1)');
      context.fillStyle = highlight;
      context.fillRect(x - 2, y, 4, floor - y);
      context.setLineDash([3, 4]);
      context.strokeStyle = 'rgba(234, 253, 255, .72)';
      context.lineWidth = 1;
      line(x, y, x, floor + 3);
      context.setLineDash([]);
      context.fillStyle = '#c2fff3';
      context.fillRect(x - 3, floor, 6, 2);
      context.beginPath();
      context.arc(x, y, 8, 0, Math.PI * 2);
      context.fillStyle = 'rgba(133, 255, 239, .21)';
      context.fill();
      context.beginPath();
      context.arc(x, y, 3.5, 0, Math.PI * 2);
      context.fillStyle = '#f3fffd';
      context.fill();
    }
  }

  function scheduleDraw() {
    if (!frame && context) frame = requestAnimationFrame(draw);
  }

  function select(index, inspect = false) {
    if (selected >= 0 && track.children[selected]) track.children[selected].tabIndex = -1;
    selected = index;
    inspecting = inspect;
    const hour = track.children[index];
    if (hour) {
      hour.tabIndex = 0;
      reading.textContent = hour.getAttribute('aria-label');
    }
    reading.hidden = !hour || (!maximum && !inspecting);
    scheduleDraw();
  }

  function showSamples(points) {
    const focusedIndex = Array.prototype.indexOf.call(track.children, document.activeElement);
    samples = points;
    maximum = samples.reduce((highest, point) => Math.max(highest, point.total), 0);
    const midnight = samples.map(point => point.hour).lastIndexOf('00:00');
    const hasDayBoundary = samples.length === 25 && midnight >= 0;
    while (track.children.length > samples.length) track.lastElementChild.remove();
    samples.forEach((point, index) => {
      let hour = track.children[index];
      if (!hour) {
        hour = document.createElement('span');
        hour.className = 'dev-wave-hour';
        hour.setAttribute('role', 'img');
        track.append(hour);
      }
      const day = hasDayBoundary ? (index < midnight ? 'Ontem, ' : 'Hoje, ') : '';
      const peak = maximum > 0 && point.total === maximum ? 'Pico · ' : '';
      const label = peak + day + point.hour + ' · ' + point.total + (point.total === 1 ? ' falha' : ' falhas');
      hour.dataset.hour = point.hour;
      hour.dataset.total = String(point.total);
      hour.setAttribute('aria-label', label);
      hour.removeAttribute('title');
      hour.tabIndex = -1;
      hour.style.setProperty('--level', (100 * point.total / (maximum || 1)) + '%');
    });
    document.getElementById('devTimelineMax').textContent = maximum || '';
    empty.textContent = samples.length ? 'Nenhuma falha no período' : 'Sem dados para o período';
    empty.hidden = maximum > 0;
    const peak = samples.findIndex(point => point.total === maximum);
    let index = peak;
    if (focusedIndex >= 0 && focusedIndex < samples.length) index = focusedIndex;
    else if (track.matches(':hover') && selected >= 0 && selected < samples.length) index = selected;
    select(index, (focusedIndex >= 0 || track.matches(':hover')) && inspecting);
  }

  function selectTarget(event) {
    const index = Array.prototype.indexOf.call(track.children, event.target);
    if (index >= 0 && (index !== selected || !inspecting)) select(index, true);
  }
  track.addEventListener('pointerover', selectTarget);
  track.addEventListener('pointerdown', selectTarget);
  track.addEventListener('pointermove', event => {
    if (event.pointerType !== 'touch' || !samples.length) return;
    const bounds = track.getBoundingClientRect();
    const index = Math.floor((event.clientX - bounds.left) * samples.length / bounds.width);
    const clamped = Math.max(0, Math.min(samples.length - 1, index));
    if (clamped !== selected || !inspecting) select(clamped, true);
  });
  track.addEventListener('focusin', selectTarget);
  track.addEventListener('keydown', event => {
    const index = Array.prototype.indexOf.call(track.children, event.target);
    if (index < 0) return;
    const last = samples.length - 1;
    const target = {ArrowLeft: Math.max(0, index - 1), ArrowRight: Math.min(last, index + 1), Home: 0, End: last}[event.key];
    if (target == null) return;
    event.preventDefault();
    track.children[target].focus({preventScroll: true});
  });

  root.addEventListener('dev:timeline', event => showSamples(event.detail));
  if (context) {
    root.classList.add('has-surface');
    if (window.ResizeObserver) new ResizeObserver(scheduleDraw).observe(field);
    else window.addEventListener('resize', scheduleDraw);
  }
  showSamples(Array.from(track.children, hour => ({hour: hour.dataset.hour, total: Number(hour.dataset.total)})));
})();
