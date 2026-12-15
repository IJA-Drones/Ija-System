import assert from 'node:assert/strict';
import test from 'node:test';
import * as layout from '../app/static/js/dev-office-layout.js';

const {
  WIDTH, HEIGHT, COL, ROW, SPINE, GATE, project, stations, farmStations, rooms, hall, yard,
  entrance, doorway, betweenRooms, guestPosition, roomFor,
} = layout;

const departments = {
  sede: ['reports', 'tech', 'repair', 'operations', 'team'],
  campo: ['orders', 'flights', 'fleet', 'agenda', 'stock'],
  gestao: ['clients', 'admin', 'support', 'documents', 'training'],
  saude: ['surveillance', 'lab', 'health', 'complaints', 'portal'],
  agro: ['agro_sales', 'agro_maps', 'agro_fleet', 'agro_orders', 'agro_team'],
  financeiro: ['accounts', 'banking', 'receipts', 'contracts', 'finance'],
};

// Undo the floor projection to check paths against the actual carpet and walls.
function floorCoordinates([px, py]) {
  const [left, top] = project(0, 0);
  const sum = (px - left) / 24;
  const diff = (py - top) / 12;
  return [(sum - diff) / 2, (sum + diff) / 2].map(n => Number(n.toFixed(6)));
}

function assertVisible([x, y], key) {
  assert.ok(x >= 0 && x < WIDTH && y >= 0 && y < HEIGHT, key);
}

function insideFarm([x, y]) {
  return x >= 19 && x <= 40 && y >= -21 && y <= -3;
}

// A straight walk down the spine can pass through both gates without a stop.
function crossesFarmEntrance(points) {
  return points.slice(1).some(([x, y], i) => {
    const [prevX, prevY] = points[i];
    return x === SPINE && prevX === SPINE && Math.min(y, prevY) <= -3 && Math.max(y, prevY) >= 0;
  });
}

test('the floor and furniture share the same 2:1 axes and vertical scale', () => {
  for (const [x, y] of [[0, 0], [SPINE, 43], [GATE, 66], [SPINE, -12]]) {
    const [px, py] = project(x, y);
    assert.deepEqual(project(x + 1, y), [px + 24, py - 12]);
    assert.deepEqual(project(x, y + 1), [px + 24, py + 12]);
    assert.deepEqual(project(x, y, 1), [px, py - 28]);
  }
});

test('25 indoor stations and five farm stations share a hall and flight yard', () => {
  assert.equal(stations.length, 25);
  assert.equal(farmStations.length, 5);
  assert.equal(rooms.size, 32);
  assert.deepEqual(new Set(rooms.keys()), new Set([...Object.values(departments).flat(), 'hall', 'yard']));
  assert.equal(new Set([...rooms.values()].map(room => String(room.floor))).size, rooms.size);
  for (const [theme, keys] of Object.entries(departments)) {
    const group = theme === 'agro' ? farmStations : stations.filter(room => room.theme === theme);
    assert.deepEqual(new Set(group.map(room => room.key)), new Set(keys));
  }
  for (const room of [...stations, ...farmStations, hall, yard]) {
    assert.equal(rooms.get(room.key), room);
    assert.ok(room.name && room.activity, room.key);
    for (const point of [room.label, room.floor, ...room.path]) assertVisible(point, room.key);
  }
});

test('only pilots on flight screens go to the yard, and unknown screens lead to the hall', () => {
  assert.equal(roomFor('flights', 'pilot'), yard);
  for (const avatar of ['default', 'technician', 'team', undefined]) {
    assert.equal(roomFor('flights', avatar), rooms.get('flights'));
  }
  for (const room of [...stations, ...farmStations]) {
    assert.equal(roomFor(room.key, 'default'), room);
    if (room.key !== 'flights') assert.equal(roomFor(room.key, 'pilot'), room);
  }
  for (const key of ['hall', 'unknown', '', undefined]) assert.equal(roomFor(key, 'pilot'), hall);
});

test('visitors stand inside their room, in the hall, on the apron or on the farm', () => {
  for (const room of rooms.values()) {
    assert.deepEqual(guestPosition(room, 1, 0), room.floor, room.key);
    const limit = room === hall ? 2 : 3;
    for (let count = 1; count <= limit; count++) {
      const positions = new Set();
      for (let index = 0; index < count; index++) {
        const point = guestPosition(room, count, index);
        assertVisible(point, room.key);
        positions.add(String(point));
        const [x, y] = floorCoordinates(point);
        if (room === hall) {
          assert.equal(x, SPINE);
          assert.ok(y > 39 && y < 49);
        } else if (room === yard) {
          assert.ok(x > 31 && x < 58 && y > 58 && y < 75);
        } else if (farmStations.includes(room)) {
          assert.ok(insideFarm([x, y]), room.key);
        } else {
          assert.ok(x > room.x && x < room.x + COL, room.key);
          assert.ok(y > room.y && y < room.y + 7, room.key);
        }
      }
      assert.equal(positions.size, count, room.key);
    }
  }
});

test('every station opens on its own aisle, and the yard connects through the gate', () => {
  for (const room of stations) {
    const [x] = floorCoordinates(room.floor);
    assert.ok(room.aisle > room.y + 7 && room.aisle < room.y + ROW, room.key);
    assert.deepEqual(room.path.map(floorCoordinates), [[x, room.aisle], [SPINE, room.aisle]], room.key);
  }
  assert.equal(floorCoordinates(yard.floor)[0], GATE);
  assert.deepEqual(yard.path.map(floorCoordinates), [[GATE, 48.5], [SPINE, 48.5]]);
  assert.deepEqual(hall.path.map(floorCoordinates), [[SPINE, 45]]);
});

test('all five farm destinations lead to the central path at the farm exit', () => {
  assert.equal(SPINE, 29);
  assert.deepEqual(new Set(farmStations.map(room => room.aisle)), new Set([-13, -4.6]));
  for (const room of farmStations) {
    const path = room.path.map(floorCoordinates);
    const [x] = floorCoordinates(room.floor);
    assert.ok(path.every(insideFarm), room.key);
    assert.deepEqual(path, [[x, room.aisle], [SPINE, room.aisle]], room.key);
    assert.ok(crossesFarmEntrance([...path, ...entrance.map(floorCoordinates)]), room.key);
  }
});

test('all 992 directed trips use the aisles, central hallway or farm paths', () => {
  const aisles = new Set([...stations, ...farmStations].map(room => room.aisle));
  let trips = 0;
  for (const from of rooms.values()) {
    for (const to of rooms.values()) {
      if (from === to) continue;
      trips++;
      const trip = from.key + ' → ' + to.key;
      const path = betweenRooms(from, to);
      assert.deepEqual(path[0], from.path[0], trip);
      assert.deepEqual(path.at(-1), to.path[0], trip);
      assert.deepEqual(path, betweenRooms(to, from).reverse(), trip);
      if (aisles.has(from.aisle) && from.aisle === to.aisle) assert.equal(path.length, 2, trip);
      const points = path.map(floorCoordinates);
      const fromFarm = farmStations.includes(from);
      const toFarm = farmStations.includes(to);
      assert.equal(crossesFarmEntrance(points), fromFarm !== toFarm, trip);
      if (fromFarm && toFarm) assert.ok(points.every(insideFarm), trip);
      for (let i = 1; i < points.length; i++) {
        const [x, y] = points[i - 1];
        const [nextX, nextY] = points[i];
        assert.ok((x === SPINE && nextX === SPINE) || (y === nextY && aisles.has(y)), trip);
      }
    }
  }
  assert.equal(trips, 992);
});

test('arrivals and departures cross the same door and reach every room from outside', () => {
  assert.deepEqual(doorway, project(SPINE, 50));
  const steps = entrance.map(floorCoordinates);
  assert.ok(steps[0][1] < 50 && steps.at(-1)[1] > 50);
  for (const [i, [x, y]] of steps.entries()) {
    assertVisible(entrance[i], 'entrance');
    assert.equal(x, SPINE);
    if (i) assert.ok(y > steps[i - 1][1]);
  }
  for (const room of rooms.values()) {
    const [x, y] = floorCoordinates(room.path.at(-1));
    assert.equal(x, SPINE, room.key);
    assert.ok(y <= steps[0][1], room.key);
    const exit = [room.floor, ...room.path, ...entrance];
    const arrival = [entrance.at(-1), ...entrance.slice(0, -1).reverse(),
      ...room.path.slice().reverse(), guestPosition(room, 1, 0)];
    assert.deepEqual(arrival, exit.reverse(), room.key);
  }
});
