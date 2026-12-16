import { presenceNames } from './dev-presence-names.js';
import { createPresenceFeed } from './dev-presence-live.js';
import { drawOffice } from './dev-presence-office.js';
import { drawGuest, salutePose } from './dev-presence-avatars.js?v=20261216-salute';
import { drawFlights } from './dev-office-yard.js';
import { HEIGHT, WIDTH, doorway, rooms, hall, yard, roomFor, betweenRooms, entrance, guestPosition } from './dev-office-layout.js';

const byId = id => document.getElementById(id);
const root = byId('devHouse');
const toggle = byId('devHouseToggle');
const stage = byId('devHouseStage');
const view = byId('devHouseView');
const flights = byId('devHouseFlights');
const table = byId('devPresenceBody');
const markers = new Map();
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
let selected = null;
let paused = reducedMotion.matches;
let visible = false;
let timer;
let frame = 0;
let zoom = 100;
let pilots = 0;
let drawn = false;
let drag = null;

function readPeople() {
  return [...table.querySelectorAll('tr[data-user-id]')].map(row => {
    const data = row.dataset;
    const nameButton = row.querySelector('.dev-person-name');
    const profile = row.cells[2].firstChild.textContent.trim();
    const login = nameButton.nextElementSibling?.textContent;
    nameButton.dataset.registeredName ??= nameButton.textContent;
    const {name, label} = presenceNames(nameButton.dataset.registeredName, profile, login, data.userId);
    if (nameButton.textContent !== name) {
      nameButton.textContent = name;
      data.filterText += ' ' + name;
    }
    nameButton.disabled = data.presenceStatus === 'offline';
    return {
      id: data.userId, row, name, label, profile, room: roomFor(data.room, data.avatar),
      avatar: data.avatar, appearance: data.appearance, status: data.presenceStatus, statusLabel: row.cells[0].textContent.trim(),
      route: data.path || row.cells[4].textContent,
      lastSeen: row.cells[3].textContent, filtered: row.classList.contains('d-none'),
    };
  });
}
let people = readPeople();

const matches = person => person.status !== 'offline' && !person.filtered;
const left = x => x*100/WIDTH + '%';
const top = y => y*100/HEIGHT + '%';
function place(node, [x, y]) {
  node.style.left = left(x);
  node.style.top = top(y);
}

function paint(canvas, person, movement) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  drawGuest(ctx, Number(person.id), person.status, movement ? frame % 8 : Math.floor(frame / 2) % 8,
    movement ? 'walk' : person.room.activity, person.avatar, person.appearance, markers.get(person.id)?.pose);
}

function removeMarker(marker) {
  marker.walk?.cancel();
  marker.button.remove();
  markers.delete(marker.person.id);
}

function walk(marker, points, leaving = false) {
  marker.standingTicks = 0;
  marker.pose = null;
  const { button, canvas } = marker;
  const animate = !paused && visible && !document.hidden && button.animate && stage.clientWidth && stage.clientHeight;
  if (marker.walk) {
    if (animate) {
      const style = getComputedStyle(button);
      marker.position = [parseFloat(style.left)*WIDTH/stage.clientWidth, parseFloat(style.top)*HEIGHT/stage.clientHeight];
    }
    marker.walk.cancel();
    marker.walk = null;
    canvas.style.transform = '';
  }
  if (!animate) {
    if (leaving) removeMarker(marker);
    else {
      marker.position = marker.home;
      place(button, marker.home);
    }
    return;
  }
  const route = [marker.position, ...points];
  const distances = [0];
  for (let i=1; i<route.length; i++) {
    const [x, y] = route[i];
    distances.push(distances[i-1] + Math.hypot(x-route[i-1][0], y-route[i-1][1]));
  }
  const length = distances.at(-1);
  if (!length) return;
  const steps = route.map(([x,y], i) => ({
    left: left(x), top: top(y), offset: distances[i]/length,
    opacity: leaving && i === route.length-1 ? 0 : 1,
  }));
  const duration = Math.max(700, length*2.75);
  marker.walk = button.animate(steps, {duration, easing:'linear'});
  const animation = marker.walk;
  marker.route = {points:route, distances, duration, length, doorway:leaving || route[0] === entrance.at(-1)};
  animation.onfinish = () => {
    if (marker.walk !== animation) return;
    marker.walk = null;
    canvas.style.transform = '';
    if (leaving) removeMarker(marker);
    else {
      marker.position = marker.home;
      place(button, marker.home);
      paint(canvas, marker.person, false);
    }
  };
}

function createMarker(person, home) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'house-person';
  button.dataset.person = person.id;
  const canvas = document.createElement('canvas');
  canvas.width = 32;
  canvas.height = 36;
  canvas.setAttribute('aria-hidden', 'true');
  const label = document.createElement('span');
  button.append(canvas, label);
  button.addEventListener('click', () => selectPerson(person.id, false));
  byId('devHouseGuests').append(button);
  const marker = { button, canvas, label, person, position: home, home, walk: null, standingTicks: 0, pose: null };
  markers.set(person.id, marker);
  place(button, home);
  return marker;
}

function updateMarker(person, home, previous, count) {
  const existing = markers.get(person.id);
  const marker = existing || createMarker(person, home);
  const { button, canvas, label } = marker;
  marker.leaving = false;
  button.classList.remove('is-leaving');
  button.disabled = false;
  button.dataset.state = person.status;
  button.dataset.room = person.room.key;
  button.dataset.neighbors = count-1;
  button.dataset.seat = Math.sign(home[0]-person.room.floor[0]);
  button.setAttribute('aria-pressed', String(selected === person.id));
  button.setAttribute('aria-label', [person.name, person.statusLabel, person.room.name].join(', '));
  label.textContent = person.label;
  button.title = person.name + ' · ' + person.room.name;
  marker.home = home;
  if (person.status !== 'online' || marker.person.appearance !== person.appearance) {
    marker.standingTicks = 0;
    marker.pose = null;
  }
  marker.person = person;
  const before = previous?.get(person.id);
  if (previous && (!before || before.status === 'offline')) {
    marker.walk?.cancel();
    marker.walk = null;
    marker.position = entrance.at(-1);
    walk(marker, [...entrance.slice(0,-1).reverse(), ...person.room.path.slice().reverse(), home]);
  } else if (before && before.room !== person.room && matches(before)) {
    if (!existing) marker.position = before.room.floor;
    walk(marker, [...betweenRooms(before.room, person.room), home]);
  } else if (!marker.walk) {
    marker.position = home;
    place(button, home);
  }
  paint(canvas, person, marker.walk);
}

function showProfile(current, group) {
  byId('devHouseProfile').hidden = !current;
  const empty = byId('devHouseEmpty');
  empty.hidden = Boolean(current);
  if (!current) {
    empty.textContent = 'Nenhuma pessoa online ou ausente com estes filtros.';
    return;
  }
  const status = byId('devHouseStatus');
  status.dataset.state = current.status;
  status.textContent = current.statusLabel;
  byId('devHouseName').textContent = current.name;
  byId('devHouseRoom').textContent = current.room.name;
  byId('devHouseRoute').textContent = current.route;
  byId('devHouseRole').textContent = current.profile;
  byId('devHouseAccess').textContent = current.lastSeen;
  byId('devHousePosition').textContent = (group.indexOf(current) + 1) + ' de ' + group.length;
  byId('devHousePrevious').disabled = byId('devHouseNext').disabled = group.length < 2;
  paint(root.querySelector('.house-portrait canvas'), current, false);
}

// The roster may exceed the room's width. Keep the selected person and new arrivals
// visible, and let the room plaque cycle through the entire roster.
function positionGroup(room, group, previous, displayed) {
  const limit = room === hall ? 2 : 3;
  const rank = person => {
    if (person.id === selected) return 0;
    const before = previous?.get(person.id);
    if (previous && (!before || before.status === 'offline' || before.room !== room)) return 1;
    return markers.has(person.id) ? 2 : 3;
  };
  const subset = group.slice().sort((a,b) => rank(a)-rank(b)).slice(0,limit);
  subset.sort((a,b) => Number(a.id)-Number(b.id));
  subset.forEach((person,i) => {
    updateMarker(person, guestPosition(room, subset.length, i), previous, subset.length);
    displayed.add(person.id);
  });
}

function render(previous) {
  if (root.hidden) return;
  if (!drawn) {
    drawOffice(byId('devHousePlan'));
    stage.style.aspectRatio = WIDTH + '/' + HEIGHT;
    stage.style.setProperty('--house-ratio', String(WIDTH / HEIGHT));
    flights.width = WIDTH;
    flights.height = HEIGHT;
    place(stage.querySelector('.house-door'), doorway);
    drawn = true;
  }
  const group = people.filter(matches);
  const oldSelection = selected;
  const current = group.find(p => p.id === selected) || group[0];
  selected = current?.id ?? null;
  for (const person of people) person.row.classList.toggle('is-located', person.id === selected);
  const displayed = new Set();
  for (const room of rooms.values()) {
    const residents = group.filter(p => p.room === room);
    const label = room.button;
    label.lastChild.textContent = residents.length;
    label.lastChild.hidden = residents.length < 2;
    label.setAttribute('aria-disabled',String(!residents.length));
    label.tabIndex = residents.length ? 0 : -1;
    label.classList.toggle('is-busy',residents.length>1);
    label.title = [room.name, ...residents.map(person => person.name)].join(' · ');
    label.classList.toggle('is-current', current?.room === room);
    positionGroup(room, residents, previous, displayed);
  }
  showProfile(current, group);
  const currentBefore = previous?.get(selected);
  if (previous && current && (oldSelection !== selected || currentBefore?.room !== current.room)) {
    centerOn(current.room.floor);
  }
  for (const [id,marker] of markers) {
    if (displayed.has(id) || marker.leaving) continue;
    const person = people.find(p => p.id === id);
    // Searching or hiding a status is not a departure.
    if (previous?.has(id) && previous.get(id).status !== 'offline' && person?.status === 'offline') {
      marker.leaving = true;
      marker.button.classList.add('is-leaving');
      marker.button.disabled = true;
      marker.button.setAttribute('aria-pressed','false');
      walk(marker, [...marker.person.room.path, ...entrance], true);
    } else removeMarker(marker);
  }
  pilots = group.filter(p => p.room === yard && p.status === 'online').length;
  drawFlights(flights,pilots,frame);
}

function centerOn([x,y], smooth = true) {
  view.scrollTo({
    left: x/WIDTH*stage.clientWidth-view.clientWidth/2,
    top: y/HEIGHT*stage.clientHeight-view.clientHeight/2,
    behavior: smooth && !paused ? 'smooth' : 'instant',
  });
}

function setZoom(value, anchor) {
  const point = anchor || [(view.scrollLeft+Math.min(view.clientWidth,stage.clientWidth)/2)*WIDTH/stage.clientWidth,
    (view.scrollTop+Math.min(view.clientHeight,stage.clientHeight)/2)*HEIGHT/stage.clientHeight];
  zoom = Math.min(250,Math.max(100,value));
  stage.style.setProperty('--house-zoom', String(zoom / 100));
  stage.style.width = zoom + '%';
  stage.style.minWidth = (8.1*zoom) + 'px';
  byId('devHouseMinus').disabled = zoom === 100;
  byId('devHousePlus').disabled = zoom === 250;
  byId('devHouseReset').textContent = zoom + '%';
  centerOn(point,false);
}

const fullscreen = byId('devHouseFullscreen');
let screenDialog = null;

function syncFullscreen() {
  const active = document.fullscreenElement === root || Boolean(screenDialog?.open);
  root.classList.toggle('is-fullscreen', active);
  document.documentElement.classList.toggle('dev-house-expanded', active);
  fullscreen.title = active ? 'Sair da tela cheia' : 'Entrar em tela cheia';
  fullscreen.setAttribute('aria-label', fullscreen.title);
  fullscreen.setAttribute('aria-pressed', String(active));
  fullscreen.firstChild.className = active ? 'bi bi-fullscreen-exit' : 'bi bi-fullscreen';
  requestAnimationFrame(() => {
    if (root.hidden) return;
    centerOn(zoom > 100 && markers.has(selected) ? markers.get(selected).home : [WIDTH/2, HEIGHT/2], false);
    fullscreen.focus({preventScroll:true});
  });
}

document.addEventListener('fullscreenchange', () => {
  if (document.fullscreenElement === root || root.classList.contains('is-fullscreen')) syncFullscreen();
});
fullscreen.addEventListener('click', async () => {
  if (screenDialog) return screenDialog.close();
  if (document.fullscreenElement === root) return document.exitFullscreen();
  if (document.fullscreenEnabled && root.requestFullscreen) {
    try {
      await root.requestFullscreen();
      return;
    } catch {
      // Embedded browsers can forbid fullscreen even after a user click.
    }
  }
  // A modal stays above the app's navigation, keeps focus inside and handles Esc.
  const dialog = document.createElement('dialog');
  dialog.className = 'house-fullscreen-dialog';
  dialog.setAttribute('aria-label', root.getAttribute('aria-label'));
  root.after(dialog);
  dialog.append(root);
  screenDialog = dialog;
  dialog.addEventListener('close', () => {
    dialog.replaceWith(root);
    screenDialog = null;
    syncFullscreen();
  }, {once:true});
  dialog.showModal();
  syncFullscreen();
});

function selectPerson(id, pan = true) {
  selected = id;
  render();
  const marker = markers.get(id);
  if (pan && marker) centerOn(marker.home);
}

function step(offset) {
  const group = people.filter(matches);
  if (!group.length) return;
  const index = group.findIndex(p => p.id === selected);
  selectPerson(group[(index + group.length + offset) % group.length].id);
}

function tick() {
  frame++;
  let doorOpen = false;
  for (const marker of markers.values()) {
    const { person, canvas } = marker;
    if (marker.walk) {
      const {points, distances, duration, length} = marker.route;
      const along = marker.walk.currentTime/duration*length;
      const i = distances.findIndex(d => d>along);
      if (i>0) {
        const [x1,y1] = points[i-1], [x2,y2] = points[i];
        if (x1 !== x2) canvas.style.transform = x2 < x1 ? 'scaleX(-1)' : '';
        if (marker.route.doorway) {
          const t = (along-distances[i-1])/(distances[i]-distances[i-1]);
          if (Math.hypot(x1+(x2-x1)*t-doorway[0],y1+(y2-y1)*t-doorway[1])<134) doorOpen = true;
        }
      }
    }
    const previousPose = marker.pose;
    if (!marker.walk && person.status === 'online') {
      marker.pose = salutePose(person.appearance, person.status, ++marker.standingTicks);
    }
    const repaint = frame%2 === 0 || previousPose !== marker.pose;
    if (marker.walk || repaint) paint(canvas, person, marker.walk);
    if (person.id === selected && repaint) paint(root.querySelector('.house-portrait canvas'), person, false);
  }
  stage.classList.toggle('door-open',doorOpen);
  if (pilots) drawFlights(flights,pilots,frame);
}

function syncAnimation() {
  const play = !root.hidden && !paused && visible && !document.hidden;
  clearInterval(timer);
  if (play) timer = setInterval(tick,125);
  for (const marker of markers.values()) {
    if (!marker.walk) continue;
    if (play) marker.walk.play();
    else marker.walk.finish();
  }
  const motion = byId('devHouseMotion');
  motion.title = paused ? 'Retomar animações' : 'Pausar animações';
  motion.setAttribute('aria-label',motion.title);
  motion.firstChild.className = paused ? 'bi bi-play-fill' : 'bi bi-pause-fill';
}

const houseLive = byId('devHouseLive');
const houseSync = byId('devHouseSync');
const presenceTab = byId('tab-presenca');
const clock = new Intl.DateTimeFormat('pt-BR', {timeStyle:'medium', timeZone:'America/Sao_Paulo'});
let liveEnabled = true;
function showConnection(state) {
  const observed = Date.parse(table.dataset.observedAt);
  const time = Number.isFinite(observed) ? clock.format(observed) : '';
  const last = time ? ' · Última leitura ' + time : '';
  houseSync.dataset.state = state;
  houseSync.textContent = {
    connecting: 'Conectando…', live: 'Atualizado às ' + time,
    offline: 'Reconectando…' + last, paused: 'Pausado' + last,
    unauthorized: 'Sessão encerrada. Entre novamente.',
  }[state];
  if (state === 'unauthorized') {
    liveEnabled = false;
    houseLive.disabled = true;
    table.dispatchEvent(new CustomEvent('dev:presenceData', {detail:{users:[]}}));
    table.dataset.expired = 'true';
    for (const marker of markers.values()) removeMarker(marker);
    for (const id of ['Name', 'Role', 'Access', 'Room', 'Route', 'Status']) byId('devHouse'+id).textContent = '';
  }
  houseLive.setAttribute('aria-pressed', String(liveEnabled));
}
const feed = createPresenceFeed({
  url: root.dataset.presenceUrl,
  onState: showConnection,
  onData: detail => table.dispatchEvent(new CustomEvent('dev:presenceData', {detail})),
});
function syncFeed() {
  if (liveEnabled && !root.hidden && !document.hidden && presenceTab.classList.contains('active')) {
    feed.start();
  } else {
    feed.stop();
    if (!houseLive.disabled) showConnection('paused');
  }
}
function setOpen(open) {
  root.hidden = !open;
  toggle.setAttribute('aria-expanded',String(open));
  toggle.querySelector('span').textContent = open ? 'Recolher escritório' : 'Ver escritório';
  if (open) {
    render();
    setZoom(zoom, zoom > 100 ? markers.get(selected)?.home : [WIDTH/2,HEIGHT/2]);
    root.scrollIntoView({block:'start', behavior:'instant'});
  } else {
    for (const marker of markers.values()) removeMarker(marker);
    for (const person of people) person.row.classList.remove('is-located');
  }
  syncFeed();
  syncAnimation();
}

for (const room of rooms.values()) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'house-room';
  button.dataset.room = room.key;
  button.append(document.createElement('span'), document.createElement('b'));
  button.firstChild.textContent = room.name;
  place(button, room.label);
  button.addEventListener('click', () => {
    const group = people.filter(p => matches(p) && p.room === room);
    const index = group.findIndex(p => p.id === selected);
    if (group.length) selectPerson(group[(index+1) % group.length].id);
  });
  room.button = button;
  byId('devHouseRooms').append(button);
}
byId('devHousePrevious').addEventListener('click', () => step(-1));
byId('devHouseNext').addEventListener('click', () => step(1));
byId('devHouseMotion').addEventListener('click', () => {
  paused = !paused;
  syncAnimation();
});
byId('devHousePlus').addEventListener('click', () => setZoom(zoom+25));
byId('devHouseMinus').addEventListener('click', () => setZoom(zoom-25));
byId('devHouseReset').addEventListener('click', () => setZoom(100, [WIDTH/2,HEIGHT/2]));
view.addEventListener('pointerdown', event => {
  if (event.pointerType !== 'mouse' || event.button !== 0 || event.target.closest('button')) return;
  drag = {x:event.clientX+view.scrollLeft, y:event.clientY+view.scrollTop};
  view.setPointerCapture(event.pointerId);
  view.classList.add('panning');
});
view.addEventListener('pointermove', event => {
  if (drag) view.scrollTo(drag.x-event.clientX,drag.y-event.clientY);
});
view.addEventListener('lostpointercapture', () => {
  drag = null;
  view.classList.remove('panning');
});
houseLive.addEventListener('click', () => {
  liveEnabled = !liveEnabled;
  syncFeed();
});
presenceTab.addEventListener('shown.bs.tab', syncFeed);
presenceTab.addEventListener('hidden.bs.tab', syncFeed);
document.addEventListener('visibilitychange', syncFeed);
window.addEventListener('pagehide', feed.stop);
window.addEventListener('pageshow', syncFeed);
table.addEventListener('dev:presence', () => {
  const previous = new Map(people.map(person => [person.id,person]));
  people = readPeople();
  render(previous);
});
table.addEventListener('click', event => {
  const row = event.target.closest('.dev-person-name')?.closest('tr');
  if (!row) return;
  const person = people.find(item => item.id === row.dataset.userId);
  if (!person || !matches(person)) return;
  selected = person.id;
  if (root.hidden) setOpen(true);
  else render();
  root.scrollIntoView({block:'start',behavior:'instant'});
  const marker = markers.get(person.id);
  if (marker) {
    setZoom(Math.max(175,zoom), marker.home);
    marker.button.focus({preventScroll:true});
  }
});

toggle.addEventListener('click', () => setOpen(root.hidden));
new IntersectionObserver(entries => {
  visible = entries[0].isIntersecting;
  syncAnimation();
}).observe(stage);
document.addEventListener('visibilitychange',syncAnimation);
reducedMotion.addEventListener('change', () => {
  paused = reducedMotion.matches;
  syncAnimation();
});
toggle.hidden = false;
const params = new URLSearchParams(location.search);
if (params.get('aba') === 'presenca' && params.get('casa') === '1' && !params.has('erro')) {
  byId('tab-presenca').addEventListener('shown.bs.tab', () => {
    setOpen(true);
    document.fonts.ready.then(() => {
      if (!root.hidden) root.scrollIntoView({block:'start',behavior:'instant'});
    });
  }, {once:true});
}
