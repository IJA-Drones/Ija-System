import assert from 'node:assert/strict';
import test from 'node:test';
import {drawGuest, salutePose} from '../app/static/js/dev-presence-avatars.js';
import {rooms} from '../app/static/js/dev-office-layout.js';

const appearances = ['country', 'woman', 'hacker', 'hacker_violet', 'airforce', 'army'];
const activities = [...new Set(Array.from(rooms.values(), room => room.activity))];
const frames = Array.from({length: 8}, (_, i) => i);

// Keep only the final visible color at each position, as the real canvas does.
function render({seed = 8, status = 'online', frame = 0, activity = 'idle', profile, appearance, pose} = {}) {
  const pixels = new Array(32 * 36).fill('');
  const ctx = {
    fillRect(x, y, w, h) {
      if (typeof this.fillStyle !== 'string' || !this.fillStyle.trim()) {
        assert.fail(`Missing color at (${x}, ${y}) in ${appearance}/${profile}/${activity} frame ${frame}`);
      }
      if (!Number.isInteger(x) || !Number.isInteger(y) || !Number.isInteger(w) || !Number.isInteger(h) ||
          x < 0 || y < 0 || w < 1 || h < 1 || x + w > 32 || y + h > 36) {
        assert.fail(`Invalid rect (${x}, ${y}, ${w}, ${h}) in ${appearance}/${profile}/${activity} frame ${frame}`);
      }
      for (let row = y; row < y + h; row++) {
        for (let col = x; col < x + w; col++) pixels[row * 32 + col] = this.fillStyle;
      }
    },
  };
  drawGuest(ctx, seed, status, frame, activity, profile, appearance, pose);
  return (from = 0, to = 36) => pixels.slice(from * 32, to * 32).join('|');
}

test('empty appearance preserves the seeded avatar and each customization is distinct', () => {
  for (const seed of [1, 7, 8, 42]) {
    const original = render({seed})();
    assert.equal(render({seed, appearance: ''})(), original);
    const variants = appearances.map(appearance => render({seed, appearance})());
    assert.equal(new Set([original, ...variants]).size, appearances.length + 1, `seed ${seed}`);
  }
});

for (const appearance of appearances) {
  test(`${appearance} stays recognizable while changing rooms and using professional equipment`, () => {
    for (const profile of ['default', 'pilot', 'technician']) {
      const head = render({appearance, profile})(0, 10);
      assert.notEqual(head, render({profile})(0, 10), `${profile} hid the chosen appearance`);
      // Compare the same standing phase above the hands and equipment.
      for (const activity of ['walk', ...activities]) {
        if (activity === 'fly' && profile !== 'pilot') continue;
        assert.equal(render({appearance, profile, activity})(0, 10), head, `${profile} / ${activity}`);
      }
    }
  });

  test(`${appearance} animates footsteps and each room's activity independently of the face`, () => {
    const steps = frames.map(frame => render({appearance, frame, activity: 'walk'})(27));
    assert.ok(new Set(steps).size > 2, 'walking needs distinct leg positions');
    for (const activity of activities) {
      const profile = activity === 'fly' ? 'pilot' : activity === 'repair' ? 'technician' : 'default';
      // Frames 0 and 4 have the same head position for seed 8, so a blink or a nod
      // alone cannot pass as an animated gesture.
      const gesture = render({appearance, profile, activity})(13, 27);
      assert.notEqual(gesture, render({appearance, profile, activity, frame: 4})(13, 27), activity);
      assert.notEqual(gesture, render({appearance, profile})(13, 27), activity);
    }
  });
}

test('every frame draws defined colors inside the 32 × 36 sprite', () => {
  for (const appearance of ['', ...appearances]) {
    for (const profile of ['default', 'pilot', 'technician', 'team']) {
      for (const activity of ['idle', 'walk', ...activities]) {
        for (const frame of frames) {
          // Cover all four haircuts and a seed with glasses over the animation cycle.
          for (const seed of [1, 2, 7, 8]) render({appearance, profile, activity, frame, seed});
          for (const status of ['away', 'offline']) render({appearance, profile, activity, frame, status});
        }
      }
    }
  }
});

for (const [appearance, start] of [['army', 64], ['airforce', 152]]) {
  test(`${appearance} raises, holds and lowers the salute for 16 ticks every 240 standing ticks`, () => {
    const cycle = Array.from({length: 16}, (_, i) => salutePose(appearance, 'online', start + i));
    const raise = cycle.slice(0, 8);
    assert.deepEqual([...new Set(raise)], [0, 1, 2, 3]);
    assert.deepEqual(raise, [...raise].sort());
    assert.deepEqual(cycle.slice(8), [...raise].reverse());
    assert.equal(cycle[7], 3);
    assert.equal(cycle[8], 3);
    for (let tick = 0; tick < 720; tick++) {
      const offset = tick % 240 - start;
      const expected = offset >= 0 && offset < 16 ? cycle[offset] : null;
      assert.equal(salutePose(appearance, 'online', tick), expected, `tick ${tick}`);
      for (const status of ['away', 'offline']) assert.equal(salutePose(appearance, status, tick), null);
    }
  });

  test(`${appearance} replaces every room's equipment with the same four salute poses`, () => {
    for (const frame of frames) {
      const standing = {appearance, frame};
      const poses = [0, 1, 2, 3].map(pose => render({...standing, pose})());
      assert.equal(new Set(poses).size, 4);
      assert.notEqual(poses[3], render(standing)());
      for (const activity of activities) {
        const profile = activity === 'fly' ? 'pilot' : activity === 'repair' ? 'technician' : 'default';
        const working = {...standing, activity, profile};
        assert.equal(render({...working, pose: null})(), render(working)());
        for (const [pose, expected] of poses.entries()) {
          assert.ok(render({...working, pose})() === expected, `${activity}, frame ${frame}, pose ${pose}`);
        }
      }
    }
  });

  test(`${appearance} ignores an outstanding salute while walking or inactive`, () => {
    for (const frame of frames) {
      for (const [status, activity] of [['online', 'walk'], ['away', 'report'], ['offline', 'fly']]) {
        const options = {appearance, frame, status, activity};
        const normal = render(options)();
        for (const pose of [0, 1, 2, 3]) assert.equal(render({...options, pose})(), normal);
      }
    }
  });
}

test('other appearances never schedule or display a salute', () => {
  for (const appearance of [undefined, '', 'country', 'woman', 'hacker', 'hacker_violet']) {
    for (let tick = 0; tick < 240; tick++) assert.equal(salutePose(appearance, 'online', tick), null);
    const options = {appearance, activity: 'fly', profile: 'pilot'};
    const normal = render(options)();
    for (const pose of [0, 1, 2, 3]) assert.equal(render({...options, pose})(), normal);
  }
});
