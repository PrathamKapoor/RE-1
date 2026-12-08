/* Original placeholder software renderer. Geometry uses +Y up and +Z forward. */
(function (root) {
  'use strict';
  const faces = [
    [[0, 1, 3, 2], .68], [[4, 6, 7, 5], .85],
    [[0, 2, 6, 4], .73], [[1, 5, 7, 3], .92],
    [[0, 4, 5, 1], .55], [[2, 3, 7, 6], 1.12]
  ];
  const near = .055;

  function createSurface(width, height) {
    return { width, height, pixels: new Uint8ClampedArray(width * height * 4),
      depth: new Float32Array(width * height) };
  }

  function basis(yaw, pitch) {
    const sy = Math.sin(yaw), cy = Math.cos(yaw);
    const sp = Math.sin(pitch), cp = Math.cos(pitch);
    return { right: [cy, 0, -sy], up: [-sy * sp, cp, -cy * sp], forward: [sy * cp, sp, cy * cp] };
  }

  function clipFace(points) {
    const clipped = [];
    let previous = points.at(-1);
    for (const point of points) {
      if ((point[2] >= near) !== (previous[2] >= near)) {
        const t = (near - previous[2]) / (point[2] - previous[2]);
        clipped.push([previous[0] + (point[0] - previous[0]) * t,
          previous[1] + (point[1] - previous[1]) * t, near]);
      }
      if (point[2] >= near) clipped.push(point);
      previous = point;
    }
    return clipped;
  }

  function triangle(surface, a, b, c, color) {
    const { width, height, pixels, depth } = surface;
    const minX = Math.max(0, Math.ceil(Math.min(a[0], b[0], c[0]) - .5));
    const maxX = Math.min(width - 1, Math.floor(Math.max(a[0], b[0], c[0]) - .5));
    const minY = Math.max(0, Math.ceil(Math.min(a[1], b[1], c[1]) - .5));
    const maxY = Math.min(height - 1, Math.floor(Math.max(a[1], b[1], c[1]) - .5));
    const area = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
    if (Math.abs(area) < 1e-8 || minX > maxX || minY > maxY) return;
    const dxA = (b[1] - c[1]) / area, dyA = (c[0] - b[0]) / area;
    const dxB = (c[1] - a[1]) / area, dyB = (a[0] - c[0]) / area;
    for (let y = minY; y <= maxY; y++) {
      let wa = dxA * (minX + .5 - c[0]) + dyA * (y + .5 - c[1]);
      let wb = dxB * (minX + .5 - c[0]) + dyB * (y + .5 - c[1]);
      for (let x = minX; x <= maxX; x++, wa += dxA, wb += dxB) {
        const wc = 1 - wa - wb;
        if (wa < -1e-7 || wb < -1e-7 || wc < -1e-7) continue;
        const invZ = wa * a[2] + wb * b[2] + wc * c[2];
        const pixel = y * width + x;
        if (invZ <= depth[pixel]) continue;
        depth[pixel] = invZ;
        const offset = pixel * 4;
        pixels[offset] = color[0];
        pixels[offset + 1] = color[1];
        pixels[offset + 2] = color[2];
      }
    }
  }

  function render(surface, boxes, camera) {
    const { width, height, pixels, depth } = surface;
    const { right, up, forward } = basis(camera.yaw, camera.pitch);
    const focus = height / (2 * Math.tan(camera.fov * Math.PI / 360));
    depth.fill(0);
    new Uint32Array(pixels.buffer).fill(0xff231811);
    for (const box of boxes) {
      const points = [];
      for (let i = 0; i < 8; i++) {
        const x = (i & 1 ? box.max[0] : box.min[0]) - camera.x;
        const y = (i & 2 ? box.max[1] : box.min[1]) - camera.y;
        const z = (i & 4 ? box.max[2] : box.min[2]) - camera.z;
        points.push([x * right[0] + z * right[2], x * up[0] + y * up[1] + z * up[2],
          x * forward[0] + y * forward[1] + z * forward[2]]);
      }
      if (points.every(point => point[2] < near)) continue;
      const fog = Math.min(.64, Math.max(0, (points[0][2] - 7) / 36));
      for (const [indices, light] of faces) {
        const polygon = clipFace(indices.map(i => points[i]));
        if (polygon.length < 3) continue;
        const projected = polygon.map(([x, y, z]) => [width * .5 + x * focus / z,
          height * .5 - y * focus / z, 1 / z]);
        const color = box.color.map((value, i) => value * light * (1 - fog) + [17, 24, 35][i] * fog);
        for (let i = 1; i < projected.length - 1; i++) {
          triangle(surface, projected[0], projected[i], projected[i + 1], color);
        }
      }
    }
    return pixels;
  }

  const api = { basis, createSurface, render };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlaceholderRenderer = api;
})(globalThis);
