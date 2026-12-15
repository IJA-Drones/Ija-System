const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../app/static/js/login-aura.js'), 'utf8');

function aura({ reduced = false, observers = true, intro = false, arrival = null } = {}) {
  const box = { width: 400, height: 220, left: 0, top: 0 };
  const frames = new Map();
  const dots = [];
  let frameId = 0;
  let transforms = 0;
  const context = {
    save() {}, restore() {}, beginPath() {}, fill() {}, drawImage() {}, fillRect() {},
    createRadialGradient() { return { addColorStop() {} }; },
    clearRect() { dots.length = 0; },
    setTransform() { transforms++; },
    arc(x, y, radius) { dots.push([x, y, radius, this.globalAlpha]); },
  };
  function target() {
    return {
      dataset: {}, listeners: {},
      addEventListener(name, callback) { this.listeners[name] = callback; },
      querySelector(selector) { return selector === '[data-aura]' ? canvas : target(); },
    };
  }
  const canvas = { ...target(), getContext: () => context, getBoundingClientRect: () => box };
  canvas.closest = selector => selector === '[data-intro]' ? intro : arrival;
  const document = { ...target(), getElementById: target, createElement: () => ({ getContext: () => context }) };
  const preference = { ...target(), matches: reduced };
  const window = target();
  const environment = {
    document, window, devicePixelRatio: 2, matchMedia: () => preference,
    requestAnimationFrame(callback) {
      frames.set(++frameId, callback);
      return frameId;
    },
    cancelAnimationFrame(id) { frames.delete(id); },
  };
  // Identical seeds let us compare the moving and paused versions of the same loop.
  let seed = 123;
  environment.Math = Object.create(Math);
  environment.Math.random = () => {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647;
  };
  if (observers) {
    environment.ResizeObserver = class {
      constructor(callback) { this.callback = callback; }
      observe(node) { node.resize = this.callback; }
    };
    environment.IntersectionObserver = class {
      constructor(callback) { this.callback = callback; }
      observe(node) { node.show = isIntersecting => this.callback([{ isIntersecting }]); }
    };
  }
  vm.runInNewContext(script, environment);
  return {
    box, frames, canvas, document, preference, window,
    get transforms() { return transforms; },
    draw(now) {
      assert.equal(frames.size, 1);
      const [id, callback] = frames.entries().next().value;
      frames.delete(id);
      callback(now);
      return dots.slice();
    },
  };
}

test('the full loop pauses offscreen and in background tabs without advancing time', () => {
  const page = aura();
  page.canvas.resize();
  assert.equal(page.frames.size, 0);
  page.canvas.show(true);
  const first = page.draw(100);
  assert.equal(first.length, 1840);
  const moving = page.draw(120);
  assert.notDeepEqual(moving[0], first[0]);
  page.canvas.show(false);
  assert.equal(page.frames.size, 0);
  page.canvas.show(true);
  assert.deepEqual(page.draw(5000), moving);
  page.document.hidden = true;
  page.document.listeners.visibilitychange();
  assert.equal(page.frames.size, 0);
  page.document.hidden = false;
  page.document.listeners.visibilitychange();
  assert.deepEqual(page.draw(8000), moving);
});

test('reduced motion draws one frame and skips redundant resizes and pointer updates', () => {
  const page = aura({ reduced: true });
  page.canvas.show(true);
  page.canvas.resize();
  assert.equal(page.draw(100).length, 1840);
  assert.equal(page.canvas.width, 700);
  assert.equal(page.canvas.height, 385);
  page.canvas.resize();
  page.canvas.listeners.pointermove({ clientX: 200, clientY: 90, pointerType: 'mouse' });
  page.canvas.listeners.pointerleave();
  assert.equal(page.frames.size, 0);
  assert.equal(page.transforms, 1);
  page.box.width = 0;
  page.canvas.resize();
  assert.equal(page.frames.size, 0);
  page.box.width = 320;
  page.canvas.resize();
  assert.equal(page.draw(200).length, 1840);
  assert.equal(page.frames.size, 0);
  page.preference.matches = false;
  page.preference.listeners.change();
  page.draw(250);
  assert.equal(page.frames.size, 1);
});

test('the pointer affects nearby particles, and the loop works without observers', () => {
  const active = aura({ observers: false });
  const passive = aura({ observers: false });
  assert.deepEqual(active.draw(100), passive.draw(100));
  active.canvas.listeners.pointermove({ clientX: 210, clientY: 102, pointerType: 'mouse' });
  passive.canvas.listeners.pointermove({ clientX: 210, clientY: 102, pointerType: 'touch' });
  const moved = active.draw(140);
  const rested = passive.draw(140);
  const affected = moved.filter((dot, index) => dot[2] > rested[index][2]).length;
  assert.ok(affected > 0 && affected < moved.length);
  active.canvas.listeners.pointerleave();
  active.preference.matches = passive.preference.matches = true;
  active.preference.listeners.change();
  passive.preference.listeners.change();
  assert.deepEqual(active.draw(180), passive.draw(180));
  assert.equal(active.frames.size, 0);
});

test('the opening cloud converges exactly to the original moving infinity', () => {
  const opening = aura({ observers: false, intro: true });
  const original = aura({ observers: false });
  assert.notDeepEqual(opening.draw(10)[0], original.draw(10)[0]);
  for (let now = 60; now < 1310; now += 50) {
    opening.draw(now);
    original.draw(now);
  }
  assert.deepEqual(opening.draw(1310), original.draw(1310));
  const still = { observers: false, reduced: true };
  assert.deepEqual(aura({ ...still, intro: true }).draw(10), aura(still).draw(10));
});

test('the successful login flies through the particles and releases its animation frame', async () => {
  let finish;
  const transition = { currentTime: 0, finished: new Promise(resolve => { finish = resolve; }) };
  const arrival = { getAnimations: () => [transition], remove() { this.removed = true; } };
  const page = aura({ arrival });
  const initial = page.draw(100);
  assert.equal(initial.length, 1840);
  transition.currentTime = 900;
  const passing = page.draw(900);
  assert.ok(passing.length < initial.length && passing.length > 0);
  finish();
  await transition.finished;
  assert.ok(arrival.removed);
  assert.equal(page.frames.size, 0);
  assert.deepEqual(page.canvas.listeners, {});
  assert.deepEqual(page.document.listeners, {});
});

test('reduced motion or missing animation support skips the arrival altogether', () => {
  for (const reduced of [false, true]) {
    const arrival = { remove() { this.removed = true; } };
    if (reduced) arrival.getAnimations = () => [{}];
    const page = aura({ arrival, reduced });
    assert.ok(arrival.removed);
    assert.equal(page.frames.size, 0);
  }
});
