import assert from 'node:assert/strict';
import test from 'node:test';
import {createPresenceFeed} from '../app/static/js/dev-presence-live.js';

function snapshot(seconds = 0) {
  return {
    observed_at: new Date(Date.UTC(2026, 11, 15, 16, 0, seconds)).toISOString(),
    users: [{user_id: 23, status: 'online', room: 'reports'}, {user_id: 8, status: 'away', room: 'tech'}],
    tracked_count: 2, online_count: 1, away_count: 1, offline_count: 0,
  };
}

function setup(t, respond, intervalMs) {
  t.mock.timers.enable({apis: ['setTimeout', 'Date'], now: 0});
  const calls = [], events = [], data = [];
  const feed = createPresenceFeed({
    url: '/dev/presence', intervalMs,
    onState: state => events.push(state),
    onData: payload => data.push(payload),
    fetcher(url, options) {
      calls.push({url, options, startedAt: Date.now()});
      return respond(calls.length, options.signal);
    },
  });
  t.after(feed.stop);
  async function tick(ms) {
    t.mock.timers.tick(ms);
    await new Promise(resolve => setImmediate(resolve));
  }
  return {feed, calls, events, data, tick};
}

test('starts fresh same-origin reads 15 seconds apart, including response time', async t => {
  const first = Promise.withResolvers();
  const {feed, calls, data, events, tick} = setup(t, n => n === 1 ? first.promise : Response.json(snapshot(15)));
  const initial = feed.start();
  assert.equal(feed.start(), initial);
  assert.equal(feed.refresh(), initial);
  await tick(5000);
  assert.equal(calls.length, 1);
  const [{url, options}] = calls;
  assert.equal(url, '/dev/presence');
  assert.equal(options.cache, 'no-store');
  assert.equal(options.redirect, 'manual');
  assert.equal(options.mode, 'same-origin');
  assert.equal(options.credentials, 'same-origin');
  assert.equal(options.headers.Accept, 'application/json');
  first.resolve(Response.json(snapshot()));
  await initial;
  assert.deepEqual(events, ['connecting', 'live']);
  assert.deepEqual(data, [snapshot()]);
  await tick(9999);
  assert.equal(calls.length, 1);
  await tick(1);
  assert.equal(calls.length, 2);
  assert.deepEqual(calls.map(call => call.startedAt), [0, 15000]);
  assert.deepEqual(data.at(-1), snapshot(15));
  await tick(2000);
  await feed.refresh();
  await tick(14999);
  assert.equal(calls.length, 3, 'manual refresh replaces the scheduled poll');
  await tick(1);
  assert.deepEqual(calls.map(call => call.startedAt), [0, 15000, 17000, 32000]);
  feed.stop();
  await tick(60000);
  assert.equal(calls.length, 4);
});

test('a slow read that exceeds a custom interval never overlaps another read', async t => {
  const first = Promise.withResolvers();
  const {feed, calls, tick} = setup(t, n => n === 1 ? first.promise : Response.json(snapshot(7)), 3000);
  const initial = feed.start();
  await tick(7000);
  assert.equal(calls.length, 1);
  assert.equal(feed.refresh(), initial);
  first.resolve(Response.json(snapshot()));
  await initial;
  await tick(1);
  assert.equal(calls.length, 2, 'one catch-up read after the previous one finishes');
});

test('pause aborts pending JSON parsing and ignores late results after restart', async t => {
  const body = Promise.withResolvers();
  const response = Response.json(snapshot());
  response.json = () => body.promise;
  const {feed, calls, events, data, tick} = setup(t, n => n === 1 ? response : Response.json(snapshot(12)));
  const initial = feed.start();
  await tick(0);
  feed.stop();
  assert.equal(calls[0].options.signal.aborted, true);
  await feed.refresh();
  await tick(60000);
  assert.equal(calls.length, 1);
  await feed.start();
  body.resolve(snapshot(20));
  await initial;
  await tick(0);
  assert.deepEqual(data, [snapshot(12)]);
  assert.deepEqual(events, ['connecting', 'connecting', 'live']);
  await tick(15000);
  assert.equal(calls.length, 3);
});

test('timeouts abort the request and recover even when the transport ignores abort', async t => {
  const stalled = Promise.withResolvers();
  const {feed, calls, events, data, tick} = setup(t, n => n === 1 ? stalled.promise : Response.json(snapshot(30)));
  feed.start();
  await tick(10000);
  assert.equal(calls[0].options.signal.aborted, true);
  assert.deepEqual(events, ['connecting', 'offline']);
  await tick(19999);
  assert.equal(calls.length, 1);
  await tick(1);
  stalled.resolve(new Response(null, {status: 401}));
  await tick(0);
  assert.deepEqual(calls.map(call => call.startedAt), [0, 30000]);
  assert.deepEqual(data, [snapshot(30)]);
  assert.deepEqual(events, ['connecting', 'offline', 'live']);
});

test('network and server failures back off to 30 seconds, then resume normal polling', async t => {
  const {feed, calls, events, data, tick} = setup(t, n => {
    if (n === 1) throw new TypeError('network');
    if (n < 5) return new Response(null, {status: 503});
    return Response.json(snapshot(n));
  });
  await feed.start();
  for (const delay of [30000, 30000, 30000, 30000, 15000]) {
    const count = calls.length;
    await tick(delay - 1);
    assert.equal(calls.length, count);
    await tick(1);
    assert.equal(calls.length, count + 1);
  }
  assert.deepEqual(data, [snapshot(5), snapshot(6)]);
  assert.deepEqual(events, ['connecting', 'offline', 'offline', 'offline', 'offline', 'live', 'live']);
});

test('expired sessions, manual redirects and login pages stop polling permanently', async t => {
  for (const response of [
    new Response(null, {status: 401}), new Response(null, {status: 403}),
    new Response(null, {status: 302, headers: {Location: '/login'}}),
    {type: 'opaqueredirect'}, {redirected: true}, {url: 'https://localhost/login?next=/dev'},
  ]) {
    await t.test(String(response.status || response.type || response.url || 'redirected'), async sub => {
      const {feed, calls, events, data, tick} = setup(sub, () => response);
      await feed.start();
      await feed.refresh();
      await feed.start();
      await tick(60000);
      assert.equal(calls.length, 1);
      assert.deepEqual(events, ['connecting', 'unauthorized']);
      assert.deepEqual(data, []);
    });
  }
});

test('bad or older snapshots leave the last valid roster untouched and allow recovery', async t => {
  const invalid = [
    new Response('<!doctype html>', {headers: {'Content-Type': 'text/html'}}),
    new Response('{', {headers: {'Content-Type': 'application/json'}}),
    ...[null, {}, snapshot(1), {...snapshot(4), observed_at: 'not a time'},
      {...snapshot(4), tracked_count: 10}, {...snapshot(4), away_count: 0},
      {...snapshot(4), users: [{user_id: 3, status: ['online']}, {user_id: 4, status: 'away'}]},
      {...snapshot(4), users: [null, {}]}, {...snapshot(4), users: [{user_id: 3, status: 'online'}, {user_id: 3, status: 'away'}]},
    ].map(payload => Response.json(payload)),
  ];
  const empty = {...snapshot(30), users: [], tracked_count: 0, online_count: 0, away_count: 0};
  const sequence = [Response.json(snapshot(3)), ...invalid, Response.json(empty)];
  const {feed, events, data} = setup(t, () => sequence.shift());
  await feed.start();
  for (const _ of invalid) {
    await feed.refresh();
    assert.equal(events.at(-1), 'offline');
    assert.equal(data.length, 1);
  }
  await feed.refresh();
  assert.deepEqual(data, [snapshot(3), empty]);
  assert.equal(events.at(-1), 'live');
});
