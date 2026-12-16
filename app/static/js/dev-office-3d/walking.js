import {stations, farmStations, roomFor, hall, yard} from '../dev-office-layout.js';

// Coordinates in the 3D scene. Only the middle aisle opens onto both grounds.
const columns = [-15.95, -10.05, -4.15, 5.6, 14.4];
const aisles = [-8, -2.5, 3, 8.5, 14];
const sideDoor = 3;
const entrance = {x: 0, z: 17, aisle: 17, title: 'Saída', activity: 'welcome'};
const gap = .73;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const ramp = (a, b, f) => a + (b - a) * clamp(f, 0, 1);

export function floorAt(x, z) {
  const u = Math.abs(x);
  if (u < 1.44 && z > 14.29) return ramp(.39, .079, (z - 14.29) / .72);
  if (u <= 18.32) {
    if (u < .42 && aisles.some(v => v !== 14 && Math.abs(z - v) < .42)) return .413;
    return .39;
  }
  const curb = x < 0 ? .193 : .168;
  if (u < 18.62) return ramp(.39, .273, (u - 18.32) / .30);
  if (u < 18.87) return ramp(.273, curb, (u - 18.62) / .25);
  if (x > 0) return x > 35.6 ? .184 : x > 28.1 ? .138 : curb;
  if (x >= -21.38) return ramp(.193, .252, (-x - 21.12) / .26);
  if (x >= -36.63) return .252;
  if (x >= -37.06) return ramp(.252, .106, (-x - 36.63) / .43);
  if (x >= -40.8) return .106;
  return .079;
}

const bays = new Map(stations.map((room, i) => [room.key, {
  x: columns[i % columns.length], aisle: aisles[Math.floor(i / columns.length)],
}]));
// The farm group is translated five metres west in main.js.
const farmX = {agro_sales: -58, agro_maps: -62.1, agro_fleet: -45.4, agro_orders: -53.8, agro_team: -49.6};
for (const room of farmStations) bays.set(room.key, {x: farmX[room.key], aisle: sideDoor});
bays.set(yard.key, {x: 33.5, aisle: sideDoor});

// The first seats are at the desks, then along the open edge of the bay.
// Crowded groups stay inside the same footprint, without a roster size cap.
const indoorSeats = [[0, 1.62], [-.76, 1.62], [.76, 1.62], [-1.52, 1.08], [1.52, 1.08],
  [-2.28, .81], [2.28, .81], [0, .81]];
const hallStops = [12, 11.1, 10.2, 9.3, 12.9, 7.5, 6.6, 5.7, 4.8, 3.9, 2.1, 1.2, .3, -.6, -1.5];

function station(room, slot) {
  const place = {key: room.key, title: room.name, activity: room.activity, slot};
  if (room === hall) {
    // Keep the central walkway and its intersections free.
    const index = Math.floor(slot / 2);
    const z = hallStops[index % hallStops.length] + (index >= hallStops.length ? (index * .347 % .56) - .28 : 0);
    return {...place, x: slot % 2 ? -.79 : .79, z, aisle: z};
  }
  const {x, aisle} = bays.get(room.key);
  if (room === yard || room.theme === 'agro') {
    const offset = [0, -.81, .81, -1.62, 1.62][Math.floor(slot / 2) % 5];
    const side = slot % 2 ? 1 : -1;
    const extra = slot < 10 ? 0 : (slot * .347 % .48);
    return {...place, x: x + offset, z: aisle + side * (.85 + extra), aisle};
  }
  const [dx, depth] = indoorSeats[slot] || [((slot * .618034) % 1 - .5) * 3.24, .99 + (slot % 3) * .084];
  return {...place, x: x + dx, z: aisle - depth, aisle};
}

function buildPath(from, to) {
  // A reassigned walker may already be on the spine or partway down an aisle.
  const points = [[from.x, from.z], [from.x, from.aisle]];
  if (from.aisle !== to.aisle) points.push([0, from.aisle], [0, to.aisle]);
  points.push([to.x, to.aisle], [to.x, to.z]);
  const runs = [];
  let length = 0;
  for (let i = 1; i < points.length; i++) {
    const [x, z] = points[i - 1], [u, v] = points[i];
    const distance = Math.hypot(u - x, v - z);
    if (!distance) continue;
    const aisle = i === 1 ? from.aisle : i === points.length - 1 ? to.aisle : z;
    runs.push({x, z, aisle, dx: (u - x) / distance, dz: (v - z) / distance,
      start: length, end: length + distance});
    length += distance;
  }
  // Leave enough time for two opposite crossings in a 15 s polling interval.
  const speed = Math.max(3.1, length / 7.25);
  for (const run of runs) {
    run.start /= speed;
    run.end /= speed;
    run.dx *= speed;
    run.dz *= speed;
  }
  return runs;
}

// Test minimum separation over the full time that both segments are occupied.
// This also catches head-on crossings between rendered frames.
function conflict(a, b, delay) {
  const start = Math.max(a.start + delay, b.start), end = Math.min(a.end + delay, b.end);
  if (start > end) return false;
  const x = a.x + (start - delay - a.start) * a.dx - b.x - (start - b.start) * b.dx;
  const z = a.z + (start - delay - a.start) * a.dz - b.z - (start - b.start) * b.dz;
  const dx = a.dx - b.dx, dz = a.dz - b.dz;
  const dt = clamp(-(x * dx + z * dz) / (dx * dx + dz * dz || 1), 0, end - start);
  return (x + dx * dt) ** 2 + (z + dz * dt) ** 2 < gap * gap;
}

function location(person, t) {
  const {origin, destination, runs, leaving, entering} = person;
  const run = runs.find(s => t < s.end);
  if (!run && leaving) return null;
  const waiting = run && t < run.start;
  if (waiting && entering) return null;
  if (!run || waiting) {
    const {x, z, aisle, title, activity} = waiting ? origin : destination;
    return {x, z, aisle, dx: 0, dz: 0, title, activity, walking: false, leaving};
  }
  const {dx, dz, start} = run;
  const x = run.x + dx * (t - start), z = run.z + dz * (t - start);
  return {x, z, dx, dz, aisle: x === 0 ? z : run.aisle, walking: true, leaving,
    title: leaving ? 'Saindo da sede' : 'A caminho de ' + destination.title, activity: 'walk'};
}

export function liveWalkers() {
  const people = new Map();
  let initialized = false;

  function advance(t) {
    const visible = new Map();
    for (const [id, person] of people) {
      const pos = location(person, t);
      if (pos) {
        const {aisle, ...publicPosition} = pos;
        visible.set(id, publicPosition);
      } else if (person.leaving) people.delete(id);
    }
    return visible;
  }

  function sync(records, t, snap = false) {
    const immediate = snap || !initialized;
    initialized = true;
    if (immediate) people.clear();
    const next = new Map(records.map(record => [record.id, roomFor(record.room, record.profile)]));
    const occupied = new Map();
    const booked = [];
    const changes = [];
    for (const [id, person] of people) {
      const current = location(person, t);
      const room = next.get(id);
      if (!current && person.leaving) {
        people.delete(id);
        continue;
      }
      const target = person.destination;
      if (!person.leaving) {
        if (!occupied.has(target.key)) occupied.set(target.key, new Set());
        occupied.get(target.key).add(target.slot);
      }
      if (room ? room.key === target.key : person.leaving) {
        // Unchanged polls must not restart a walk or reshuffle the room.
        booked.push(...person.runs.filter(run => run.end > t));
        next.delete(id);
        continue;
      }
      people.delete(id);
      next.delete(id);
      if (room || current) changes.push({id, room, current});
    }
    // Let those nearest the aisle clear the threshold before colleagues behind them.
    const toAisle = ({current}) => current ? Math.abs(current.z - current.aisle) : Infinity;
    changes.sort((a, b) => toAisle(a) - toAisle(b));
    for (const [id, room] of next) changes.push({id, room, current: null});

    for (const {id, room, current} of changes) {
      let destination = entrance;
      if (room) {
        if (!occupied.has(room.key)) occupied.set(room.key, new Set());
        const slots = occupied.get(room.key);
        let slot = 0;
        while (slots.has(slot)) slot++;
        slots.add(slot);
        destination = station(room, slot);
      }
      const origin = current || entrance;
      const runs = immediate ? [] : buildPath(origin, destination);
      let depart = t;
      while (runs.some(a => booked.some(b => conflict(a, b, depart)))) depart += .25;
      for (const run of runs) {
        run.start += depart;
        run.end += depart;
      }
      booked.push(...runs);
      people.set(id, {origin, destination, runs, leaving: !room, entering: !current});
    }
  }

  return {sync, advance};
}
