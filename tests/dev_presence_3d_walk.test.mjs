import assert from 'node:assert/strict';
import test from 'node:test';
import {rooms, stations, farmStations, hall, yard} from '../app/static/js/dev-office-layout.js';
import {floorAt, liveWalkers} from '../app/static/js/dev-office-3d/walking.js';

const record = (id, room, profile = 'default') => ({id, room, profile});
const xy = ({x, z}) => [x, z];
const distance = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);

test('first snapshot places everyone in their actual room and never generates travel', () => {
  const engine = liveWalkers();
  const users = [...rooms.keys()].map((room, i) => record(i + 1, room));
  engine.sync(users, 32);
  const first = engine.advance(32);
  assert.equal(first.size, 32);
  assert.equal(new Set([...first.values()].map(p => xy(p).join(','))).size, 32);
  for (const {id, room} of users) {
    const p = first.get(id);
    assert.equal(p.title, rooms.get(room).name);
    assert.equal(p.activity, rooms.get(room).activity);
    assert.deepEqual([p.walking, p.leaving, p.dx, p.dz], [false, false, 0, 0]);
    if (farmStations.includes(rooms.get(room))) assert.ok(p.x < -40);
    if (stations.includes(rooms.get(room))) assert.ok(Math.abs(p.x) < 19);
  }
  engine.sync(users.reverse(), 45);
  assert.deepEqual(engine.advance(1e5), first);
});

test('flight screens separate pilots from control staff and unknown screens use the hall', () => {
  const engine = liveWalkers();
  engine.sync([record(1, 'flights', 'pilot'), record(2, 'flights', 'team'),
    record(3, 'unknown', 'pilot'), record(4, 'agro_orders', 'pilot')], 0);
  const state = engine.advance(0);
  assert.equal(state.get(1).title, yard.name);
  assert.ok(state.get(1).x > 28);
  assert.equal(state.get(2).title, rooms.get('flights').name);
  assert.ok(state.get(2).x < 19);
  assert.equal(state.get(3).title, hall.name);
  assert.ok(state.get(4).x < -40);
});

test('a real arrival and logout use the front steps, then remove the departed visitor', () => {
  const engine = liveWalkers();
  engine.sync([], 0);
  engine.sync([record(91, 'reports')], 3);
  const entry = engine.advance(3).get(91);
  assert.deepEqual(xy(entry), [0, 17]);
  assert.ok(entry.walking && !entry.leaving && entry.dz < 0);
  const inRoom = engine.advance(18).get(91);
  assert.ok(!inRoom.walking && !inRoom.leaving);
  engine.sync([], 18);
  const departing = engine.advance(18).get(91);
  assert.ok(departing.walking && departing.leaving);
  assert.deepEqual(xy(departing), xy(inRoom));
  engine.sync([], 19);
  let last;
  for (let t = 19; t < 33; t += .015) {
    const p = engine.advance(t).get(91);
    if (!p) break;
    assert.ok(p.leaving);
    last = p;
  }
  assert.ok(last.x === 0 && last.z > 16.9);
  assert.equal(engine.advance(33).size, 0);
});

test('every directed pair reaches the new room within one polling period via the floor plan', () => {
  const engine = liveWalkers();
  const aisles = [-8, -2.5, 3, 8.5, 14];
  const startPositions = new Map();
  for (const room of rooms.keys()) {
    engine.sync([record(1, room)], 0, true);
    startPositions.set(room, engine.advance(0).get(1));
  }
  let trips = 0;
  for (const from of rooms.keys()) for (const to of rooms.keys()) {
    if (from === to) continue;
    const label = from + ' → ' + to;
    engine.sync([record(1, from)], 0, true);
    const start = engine.advance(0).get(1);
    engine.sync([record(1, to)], 1);
    const end = startPositions.get(to);
    for (let i = 0; i < 100; i++) {
      const p = engine.advance(1 + i / 10).get(1);
      assert.ok(p.dx === 0 || p.dz === 0, label);
      assert.ok(p.x === 0 || p.x === start.x || p.x === end.x || aisles.includes(p.z)
        || (Math.abs(p.x) < 1 && [start.z, end.z].includes(p.z)), label);
      if (Math.abs(p.x) > 18.3 && p.dx) assert.equal(p.z, 3, label);
    }
    assert.deepEqual(engine.advance(16).get(1), end, label);
    trips++;
  }
  assert.equal(trips, 992);
});

test('polling while walking preserves the route and changing rooms redirects from the current position', () => {
  const engine = liveWalkers();
  const other = liveWalkers();
  for (const e of [engine, other]) {
    e.sync([record(4, 'agro_sales')], 0);
    e.sync([record(4, 'finance')], 1);
  }
  engine.sync([record(4, 'finance')], 3);
  const bridge = engine.advance(3.5).get(4);
  assert.deepEqual(bridge, other.advance(3.5).get(4));
  assert.ok(bridge.x < -21 && bridge.x > -37);
  engine.sync([record(4, 'reports')], 3.5);
  assert.deepEqual(xy(engine.advance(3.5).get(4)), xy(bridge));
  assert.equal(engine.advance(3.6).get(4).z, 3);
  assert.equal(engine.advance(19.5).get(4).title, 'Relatórios');

  engine.sync([], 20);
  const exit = engine.advance(25).get(4);
  assert.ok(exit.walking && exit.leaving);
  engine.sync([record(4, 'team')], 25);
  const back = engine.advance(25).get(4);
  assert.deepEqual(xy(back), xy(exit));
  assert.ok(!back.leaving && back.walking);
  assert.equal(engine.advance(40).get(4).title, 'Equipe');
});

test('snap clears in-flight arrivals, queues and departures even when the list is empty', () => {
  const engine = liveWalkers();
  engine.sync([record(1, 'tech')], 0);
  engine.sync([record(2, 'lab'), record(3, 'reports')], 2);
  engine.sync([], 2.1, true);
  assert.equal(engine.advance(2.1).size, 0);
  assert.equal(engine.advance(50).size, 0);
  engine.sync([record(2, 'agro_team')], 50, true);
  assert.equal(engine.advance(50).get(2).walking, false);
  assert.ok(engine.advance(50).get(2).x < -40);
});

test('shared stops stay stable and incoming groups wait for a clear route', () => {
  const engine = liveWalkers();
  const team = Array.from({length: 8}, (_, i) => record(i + 1, 'reports'));
  engine.sync([], 0);
  engine.sync(team, 1);
  assert.equal(engine.advance(1).size, 1);
  for (let frame = 0; frame <= 900; frame++) {
    const positions = [...engine.advance(1 + frame / 60).values()];
    for (const [i, p] of positions.entries()) {
      for (const other of positions.slice(0, i)) assert.ok(distance(p, other) >= .729);
    }
  }
  const settled = engine.advance(20);
  assert.equal(settled.size, team.length);
  assert.ok([...settled.values()].every(p => !p.walking));
  engine.sync(team.slice(1).reverse(), 21);
  assert.deepEqual(engine.advance(22).get(3), settled.get(3));
  const crowd = Array.from({length: 90}, (_, i) => record(i + 1, 'tech'));
  engine.sync(crowd, 22, true);
  const positions = [...engine.advance(22).values()];
  assert.equal(new Set(positions.map(p => xy(p).join(','))).size, crowd.length);
  assert.ok(positions.every(p => Math.abs(p.x + 15.95) < 2.5 && p.z > 1 && p.z < 2.3));
});

test('opposing moves cannot cross through each other at the same instant', () => {
  const engine = liveWalkers();
  engine.sync([record(1, 'reports'), record(2, 'flights')], 0);
  engine.sync([record(1, 'flights'), record(2, 'reports')], 1);
  for (let i = 0; i < 750; i++) {
    const state = engine.advance(1 + i / 50);
    assert.ok(distance(state.get(1), state.get(2)) >= .729);
  }
  const end = engine.advance(16);
  assert.ok(!end.get(1).walking && !end.get(2).walking);
  assert.equal(end.get(1).title, 'Controle de voo');
  assert.equal(end.get(2).title, 'Relatórios');
});

test('a simultaneous group logout clears the room threshold before the back row leaves', () => {
  const engine = liveWalkers();
  engine.sync(Array.from({length: 8}, (_, id) => record(id, 'team')), 0);
  engine.sync([], 1);
  for (let frame = 0; frame < 900; frame++) {
    const positions = [...engine.advance(1 + frame / 60).values()];
    for (const [i, p] of positions.entries()) {
      assert.ok(p.leaving);
      for (const other of positions.slice(0, i)) assert.ok(distance(p, other) >= .729);
    }
  }
  assert.equal(engine.advance(16).size, 0);
});

test('feet clear the front and lateral steps, the bridge and both grounds', () => {
  assert.ok(floorAt(0, 17) < .10);
  assert.ok(floorAt(0, 14.7) > floorAt(0, 15));
  assert.ok(floorAt(0, 14) > floorAt(0, 14.7));
  assert.ok(floorAt(0, 3) > .40);
  for (const side of [-1, 1]) {
    assert.ok(floorAt(side * 18, 3) > floorAt(side * 18.5, 3));
    assert.ok(floorAt(side * 18.5, 3) > floorAt(side * 19, 3));
  }
  assert.ok(floorAt(-29, 3) >= .25 && floorAt(-29, 3) < .26);
  assert.ok(floorAt(-58, 3) >= .06 && floorAt(-58, 3) < .09);
  assert.ok(floorAt(33, 3) >= .12 && floorAt(33, 3) < .15);
});
