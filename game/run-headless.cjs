'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { crc32, deflateSync } = require('node:zlib');
const { performance } = require('node:perf_hooks');
const sim = require('./gameplay.js'), level = require('./level.js'), renderer = require('./render.js');

function png(surface) {
  const { width, height, pixels } = surface;
  const chunk = (kind, data) => {
    const name = Buffer.from(kind);
    const result = Buffer.alloc(12 + data.length);
    result.writeUInt32BE(data.length);
    name.copy(result, 4);
    data.copy(result, 8);
    result.writeUInt32BE(crc32(result.subarray(4, 8 + data.length)), 8 + data.length);
    return result;
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width);
  header.writeUInt32BE(height, 4);
  header[8] = 8;
  header[9] = 6;
  const stride = width * 4;
  const rows = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) rows.set(pixels.subarray(y * stride, (y + 1) * stride), y * (stride + 1) + 1);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk('IHDR', header), chunk('IDAT', deflateSync(rows)), chunk('IEND', Buffer.alloc(0))]);
}

const output = path.join(__dirname, '.runtime', 'capture');
fs.mkdirSync(output, { recursive: true });
const surface = renderer.createSurface(480, 270);
const game = sim.createGame(level.createLevel());
const draw = () => {
  const camera = sim.camera(game);
  renderer.render(surface, level.sceneBoxes(game, camera), camera);
};
function capture(name) {
  assert.ok(surface.depth.filter(depth => depth > 0).length > surface.depth.length * .65);
  fs.writeFileSync(path.join(output, name), png(surface));
}

draw();
const startupMs = performance.now();
capture('01-entry.png');
const samples = [];
function advance(input, frames) {
  for (let i = 0; i < frames; i++) {
    const start = performance.now();
    sim.tick(game, input, 1 / 60);
    draw();
    samples.push(performance.now() - start);
  }
}
advance({}, 31);
advance({ forward: 1 }, 150);
assert.match(sim.interact(game), /opening$/);
advance({}, 45);
advance({ forward: 1, run: true }, 131);
assert.equal(game.player.y, 1.08);
capture('02-upper-room.png');
advance({ aim: true, fire: true }, 65);
assert.equal(game.enemy.health, 0);
capture('03-after-drone.png');
const measured = samples.slice(31);
const mean = measured.reduce((sum, value) => sum + value, 0) / measured.length;
const quantiles = measured.toSorted((a, b) => a - b);
const report = { architecture: process.arch, node: process.version, resolution: '480x270',
  processToFirstRenderedFrameMs: +startupMs.toFixed(3), warmupFrames: 31, sampleFrames: measured.length,
  simulationAndRasterMeanMs: +mean.toFixed(3),
  simulationAndRasterP95Ms: +quantiles[Math.ceil(measured.length * .95) - 1].toFixed(3),
  processRssAfterRouteBytes: process.memoryUsage.rss(), finalHealth: game.player.health,
  shots: game.shots, enemyHealth: game.enemy.health,
  captureFolder: path.relative(process.cwd(), output) };
fs.writeFileSync(path.join(output, 'performance.json'), JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify(report, null, 2));
