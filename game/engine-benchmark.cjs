'use strict';
const { performance } = require('node:perf_hooks');
const { createSurface, render } = require('./render.js');

const surface = createSurface(480, 270);
const boxes = Array.from({ length: 144 }, (_, i) => {
  const x = (i % 12 - 6) * .72;
  const z = 4 + Math.floor(i / 12) * .8;
  return { min: [x, 0, z], max: [x + .45, .35 + (i % 8) * .18, z + .48],
    color: [45 + i % 31, 110 + i % 63, 140] };
});
boxes.push({ min: [-13, -.2, 0], max: [13, 0, 18], color: [97, 97, 115] });
const camera = { x: 0, y: 3, z: 1, yaw: 0, pitch: -.21, fov: 58 };
const samples = [];
let firstFrameMs;
for (let frame = 0; frame < 211; frame++) {
  camera.yaw = Math.sin(frame / 30) * .29;
  const start = performance.now();
  render(surface, boxes, camera);
  const elapsed = performance.now() - start;
  if (frame === 0) firstFrameMs = elapsed;
  if (frame > 30) samples.push(elapsed);
}
const sorted = samples.toSorted((a, b) => a - b);
const mean = samples.reduce((sum, value) => sum + value, 0) / samples.length;
const pixelsDrawn = surface.depth.reduce((sum, depth) => sum + Number(depth > 0), 0);
if (pixelsDrawn < 1000) throw Error('Benchmark did not draw visible geometry');
console.log(JSON.stringify({ runtime: process.version, arch: process.arch, boxes: boxes.length,
  resolution: '480x270', warmupFrames: 31, sampleFrames: samples.length, pixelsDrawn,
  firstFrameMs: +firstFrameMs.toFixed(3), meanMs: +mean.toFixed(3),
  p95Ms: +sorted[Math.ceil(samples.length * .95) - 1].toFixed(3) }, null, 2));
