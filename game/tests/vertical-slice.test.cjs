'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const sim = require('../gameplay.js');
const room = require('../level.js');
const { createSurface, render } = require('../render.js');

test('the placeholder facility connects spawn, corridor, stairs and the drone room', () => {
  assert.equal(typeof room.createLevel, 'function', 'facility layout is not implemented');
  const game = sim.createGame(room.createLevel());
  const advance = (input, frames) => {
    for (let i = 0; i < frames; i++) sim.tick(game, input, 1 / 60);
  };
  advance({ forward: 1 }, 150);
  assert.ok(game.player.z > 5 && game.player.z < 5.8, 'closed door stops the walk');
  assert.match(sim.interact(game), /opening$/);
  advance({}, 45);
  advance({ forward: 1, run: true }, 131);
  assert.ok(game.player.z > 14.6 && game.player.z < 16, 'passed through the hall and into the room');
  assert.ok(Math.abs(game.player.y - 1.08) < .001, 'climbed all six risers');
  advance({ aim: true, fire: true }, 65);
  assert.equal(game.enemy.health, 0, 'can disable the drone after reaching its room');
  const surface = createSurface(240, 135);
  assert.equal(typeof room.sceneBoxes, 'function', 'facility visuals are not implemented');
  render(surface, room.sceneBoxes(game), sim.camera(game));
  assert.ok(surface.depth.filter(value => value > 0).length > 20000, 'indoor view has solid geometry');
  advance({ forward: -1, run: true }, 160);
  assert.ok(game.player.z < 6 && game.player.y === 0, 'can descend and return through the open door');
});
