'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const sim = require('../gameplay.js');

function feature(name) {
  assert.equal(typeof sim[name], 'function', name + ' is not implemented');
  return sim[name];
}
function near(actual, expected, epsilon = 1e-6) {
  assert.ok(Math.abs(actual - expected) <= epsilon, String(actual) + ' differs from ' + expected);
}
const floor = { min: [-20, -1, -20], max: [20, 0, 20] };
const wall = { min: [-4, 0, 2], max: [4, 3, 2.2] };
function frame(game, input, count) {
  for (let i = 0; i < count; i++) sim.tick(game, input, 1 / 60);
}

test('camera-relative forward rotates into +X and diagonals stay normalized', () => {
  const move = feature('movement');
  assert.deepEqual(move(0, 1, 0), [0, 1]);
  const [x, z] = move(0, 1, Math.PI / 2);
  near(x, 1); near(z, 0);
  near(Math.hypot(...move(1, 1, .4)), 1);
});
test('continuous look uses sensitivity, wraps yaw and clamps both pitch edges', () => {
  const look = feature('look');
  near(look({ yaw: 0, pitch: 0 }, 75, 0, .002).yaw, .15);
  near(look({ yaw: 0, pitch: 0 }, 0, 90000, .002).pitch, -1.25);
  near(look({ yaw: Math.PI, pitch: 0 }, 10, -90000, .002).pitch, 1.25);
  assert.ok(look({ yaw: Math.PI, pitch: 0 }, 10, 0, .002).yaw < 0);
});
test('aim transitions both ways and is independent of frame subdivision', () => {
  const blend = feature('aimBlend');
  const half = blend(0, true, 1 / 60);
  assert.ok(half > 0 && half < 1);
  near(blend(half, true, 1 / 60), blend(0, true, 1 / 30));
  const exit = blend(half, false, 1 / 60);
  assert.ok(exit > 0 && exit < half);
  const game = sim.createGame({ solids: [floor] });
  game.settings.hipFov = 70;
  game.settings.aimFov = 36;
  game.player.aim = .5;
  near(sim.camera(game).fov, 53);
});
test('camera sweep covers lateral shoulder offset and keeps a radius ahead of walls', () => {
  const camera = feature('camera');
  const rearWall = { min: [-3, 0, -1], max: [3, 3, -.8] };
  const game = sim.createGame({ solids: [floor, rearWall] });
  assert.ok(camera(game).z >= -.67);
  game.solids = [floor];
  assert.ok(camera(game).z < -2);
  game.solids.push({ min: [.25, 0, -4], max: [.4, 3, 1] });
  game.player.aim = 1;
  assert.ok(camera(game).x < .14);
});
test('running gains distance and movement stops at a wall', () => {
  const create = feature('createGame');
  const walk = create({ solids: [floor] });
  const run = create({ solids: [floor] });
  frame(walk, { forward: 1 }, 20);
  frame(run, { forward: 1, run: true }, 20);
  assert.ok(run.player.z > walk.player.z + .5);
  run.solids.push(wall);
  frame(run, { forward: 1, run: true }, 140);
  near(run.player.z, 1.7, .09);
});
test('player ascends and descends small steps but cannot climb a tall ledge', () => {
  const create = feature('createGame');
  const steps = [1, 2, 3].map((height, i) =>
    ({ min: [-2, 0, .9 + i * .55], max: [2, height * .18, 1.45 + i * .55] }));
  const game = create({ solids: [floor, ...steps] });
  frame(game, { forward: 1 }, 43);
  near(game.player.y, .54);
  frame(game, { forward: -1 }, 45);
  near(game.player.y, 0);
  game.solids = [floor, { min: [-2, 0, .9], max: [2, .45, 3] }];
  frame(game, { forward: 1 }, 60);
  near(game.player.y, 0);
  assert.ok(game.player.z < .66);
});
test('crossing a narrow corridor slides along its side collision', () => {
  const create = feature('createGame');
  const game = create({ solids: [floor,
    { min: [-2, 0, -2], max: [-.65, 3, 10] },
    { min: [.65, 0, -2], max: [2, 3, 10] }] });
  frame(game, { forward: 1, right: 1, run: true }, 75);
  assert.ok(game.player.x <= .351 && game.player.z > 3);
});
test('closed door blocks, opens by interaction and defers closing across the player', () => {
  const create = feature('createGame');
  const game = create({ solids: [floor], doors: [{ ...wall, id: 'test door' }] });
  frame(game, { forward: 1 }, 100);
  assert.ok(game.player.z < 1.75);
  assert.equal(sim.interact(game), 'test door opening');
  frame(game, {}, 60);
  frame(game, { forward: 1 }, 9);
  assert.ok(game.player.z > 1.98 && game.player.z < 2.22);
  assert.equal(sim.interact(game), 'test door closing');
  frame(game, {}, 80);
  near(game.doors[0].open, 1);
  frame(game, { forward: 1 }, 30);
  frame(game, {}, 60);
  near(game.doors[0].open, 0);
  assert.ok(game.player.z > 2.5);
});
test('damage clamps at zero, and death suppresses player movement and firing', () => {
  const damage = feature('damage');
  const game = sim.createGame({ solids: [floor] });
  damage(game.player, 30);
  assert.equal(game.player.health, 70);
  damage(game.player, 90);
  assert.equal(game.player.health, 0);
  const ammo = game.player.ammo;
  frame(game, { forward: 1, fire: true, aim: true }, 30);
  assert.equal(game.player.z, 0);
  assert.equal(game.player.ammo, ammo);
});
test('held fire respects cadence, runs out of ammo and damages a centered enemy', () => {
  const create = feature('createGame');
  const game = create({ solids: [floor], enemy: { x: 0, z: 4, passive: true } });
  game.player.ammo = 2;
  frame(game, { aim: true, fire: true }, 1);
  assert.equal(game.player.ammo, 1);
  assert.equal(game.enemy.health, 30);
  frame(game, { aim: true, fire: true }, 12);
  assert.equal(game.player.ammo, 1);
  frame(game, { aim: true, fire: true }, 25);
  assert.equal(game.player.ammo, 0);
  assert.equal(game.enemy.health, 0);
});
test('a wall blocks fire even with an enemy centered on aim', () => {
  const create = feature('createGame');
  const game = create({ solids: [floor, wall], enemy: { x: 0, z: 4, passive: true } });
  frame(game, { aim: true, fire: true }, 30);
  assert.equal(game.enemy.health, 60);
});
test('enemy closes distance and attacks at a repeatable cadence', () => {
  const create = feature('createGame');
  const game = create({ solids: [floor], enemy: { x: 0, z: 3 } });
  frame(game, {}, 270);
  assert.ok(game.enemy.z < 1.5);
  assert.ok(game.player.health < 100 && game.player.health > 0);
});
test('pickup has range and line of sight, and applies once', () => {
  const create = feature('createGame');
  const supply = { id: 'ammo', x: 0, y: 0, z: 3, kind: 'ammo', amount: 4 };
  const game = create({ solids: [floor, wall], pickups: [supply] });
  assert.equal(sim.interact(game), '');
  game.player.z = 1.55;
  assert.equal(sim.interact(game), '');
  game.solids = [floor];
  const ammo = game.player.ammo;
  assert.equal(sim.interact(game), 'ammo collected');
  assert.equal(game.player.ammo, ammo + 4);
  assert.equal(sim.interact(game), '');
});
