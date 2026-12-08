/* All geometry is original procedural placeholder art. */
(function (root) {
  'use strict';
  const sim = typeof module === 'object' && module.exports ? require('./gameplay.js') : root.PlaceholderGameplay;
  const concrete = [89, 116, 128], floor = [74, 87, 96], ceiling = [54, 72, 82];
  const teal = [32, 183, 169], amber = [255, 189, 95], navy = [36, 56, 70];
  const light = [190, 239, 228], rust = [138, 71, 56], gray = [157, 167, 162];
  const box = (min, max, color) => ({ min, max, color });

  function createLevel() {
    const solids = [
      box([-5.4, -.35, -3.9], [5.4, 0, 10.1], floor),
      box([-5.5, 0, -4], [5.5, 3.7, -3.7], concrete),
      box([-5.5, 0, -4], [-5.2, 3.7, 6.1], concrete),
      box([5.2, 0, -4], [5.5, 3.7, 6.1], concrete),
      box([-5.5, 3.35, -4], [5.5, 3.65, 6.1], ceiling),
      box([-5.2, 0, 5.8], [-.91, 3.35, 6.06], concrete),
      box([.91, 0, 5.8], [5.2, 3.35, 6.06], concrete),
      box([-.91, 2.2, 5.76], [.91, 3.35, 6.07], navy),
      box([-1.15, 0, 6.06], [-.82, 3.2, 13.52], concrete),
      box([.82, 0, 6.06], [1.15, 3.2, 13.52], concrete),
      box([-1.15, 3.05, 6], [1.15, 3.28, 10.1], ceiling),
      box([-1.15, 4.05, 10.1], [1.15, 4.28, 13.52], ceiling),
      box([-5.65, .65, 13.52], [5.65, 1.08, 22], floor),
      box([-5.65, 1.08, 13.28], [-.82, 4.6, 13.52], concrete),
      box([.82, 1.08, 13.28], [5.65, 4.6, 13.52], concrete),
      box([-5.65, 1.08, 13.28], [-5.4, 4.6, 22], concrete),
      box([5.4, 1.08, 13.28], [5.65, 4.6, 22], concrete),
      box([-5.65, 1.08, 21.75], [5.65, 4.6, 22], concrete),
      box([-5.65, 4.35, 13.28], [5.65, 4.6, 22], ceiling),
      box([-4.55, 0, 1.45], [-3.05, .78, 3.4], navy),
      box([2.82, 0, 2], [4.34, 1.04, 3.35], navy),
      box([-4.7, 1.08, 16.2], [-2.4, 2.1, 18.55], navy),
      box([2.46, 1.08, 18.3], [4.64, 1.91, 20.8], navy)
    ];
    const scenery = [
      box([-1.07, 0, 5.67], [-.91, 2.34, 5.8], teal),
      box([.91, 0, 5.67], [1.07, 2.34, 5.8], teal),
      box([-1.07, 2.2, 5.65], [1.07, 2.35, 5.8], teal),
      box([-.66, 2.25, 5.626], [.66, 2.3, 5.654], light),
      box([-4.91, .25, 5.755], [-1.16, .39, 5.8], teal),
      box([1.16, .25, 5.755], [4.91, .39, 5.8], teal),
      box([2.85, .82, 1.97], [4.31, .94, 2.01], amber),
      box([-4.51, .75, 1.45], [-3.09, .8, 3.4], gray),
      box([-4.3, 2.15, 5.72], [-2.12, 2.92, 5.79], navy),
      box([-4.18, 2.38, 5.7], [-2.24, 2.51, 5.72], light),
      box([-4.18, 2.58, 5.7], [-3.51, 2.69, 5.72], teal),
      box([-4.18, 2.26, 5.7], [-2.68, 2.32, 5.72], gray),
      box([2.24, 1.6, 5.73], [4.44, 2.94, 5.79], navy),
      box([2.38, 1.74, 5.712], [4.31, 1.86, 5.74], amber),
      box([2.38, 2.58, 5.712], [4.31, 2.7, 5.74], amber),
      box([-2.85, .006, 1.4], [-2.8, .018, 4.75], amber),
      box([2.59, .006, -.8], [2.64, .018, 4.75], amber),
      box([-.47, 3.285, -1.8], [.47, 3.34, 4.8], light),
      box([-.29, 3.01, 6.5], [.29, 3.045, 9.8], light),
      box([-.5, 4.285, 14], [.5, 4.34, 21.3], light),
      box([-5.2, 2.89, 21.70], [5.2, 3.03, 21.75], rust),
      box([-2.05, 2.99, 21.67], [2.05, 3.11, 21.72], amber)
    ];
    for (let index = 0; index < 6; index++) {
      const z = 10.1 + index * .57;
      const y = (index + 1) * .18;
      solids.push(box([-.82, 0, z], [.82, y, z + .57], index % 2 ? concrete : floor));
      scenery.push(box([-.77, y, z + .018], [.77, y + .009, z + .074], amber));
    }
    for (let z = 6.5; z < 10; z += 1) {
      scenery.push(box([-.823, .17, z], [-.802, .29, z + .6], teal),
        box([.802, .17, z], [.823, .29, z + .6], teal));
    }
    return { solids, scenery, spawn: { pitch: -.045 },
      doors: [{ id: 'Hall shutter', min: [-.91, 0, 5.8], max: [.91, 2.2, 5.98], color: [69, 105, 112] }],
      pickups: [{ id: 'Charge pack', kind: 'ammo', amount: 5, x: -2.3, y: 0, z: 2.75 },
        { id: 'Repair kit', kind: 'health', amount: 40, x: 2.11, y: 1.08, z: 16.16 }],
      enemy: { x: 0, y: 1.08, z: 18.86 } };
  }

  function sceneBoxes(game, view = sim.camera(game)) {
    const boxes = game.solids.concat(game.scenery);
    for (const door of game.doors) {
      if (door.open >= .999) continue;
      const panel = sim.doorwayBlock(door);
      boxes.push(panel);
      for (let i = 1; i <= 3; i++) {
        const height = panel.min[1] + .47 * i;
        boxes.push(box([panel.min[0] + .07, height, panel.min[2] - .015],
          [panel.max[0] - .07, height + .04, panel.min[2]], navy));
      }
      boxes.push(box([-.4, panel.min[1] + .35, panel.min[2] - .019],
        [.4, panel.min[1] + .48, panel.min[2]], amber));
    }
    const p = game.player;
    if (view.distance > .78 && p.health) {
      const suit = [33, 79, 93];
      const figure = (x, y, z, w, h, d, color) =>
        boxes.push(box([p.x + x, p.y + y, p.z + z], [p.x + x + w, p.y + y + h, p.z + z + d], color));
      figure(-.25, .56, -.16, .5, .7, .32, suit);
      figure(-.205, 1.26, -.142, .41, .4, .284, navy);
      figure(-.18, 1.38, -.157, .36, .095, .022, light);
      figure(-.23, .62, -.245, .46, .52, .112, gray);
      figure(-.16, .7, -.269, .32, .115, .024, teal);
      figure(-.24, 0, -.13, .19, .59, .29, navy);
      figure(.05, 0, -.13, .19, .59, .29, navy);
      figure(-.33, .63, -.14, .1, .48, .23, suit);
      figure(.23, .68, -.06, .1, .45, .24, suit);
    }
    const e = game.enemy;
    if (e) {
      const y = e.y + (e.health ? .46 : 0);
      boxes.push(box([e.x - .42, y, e.z - .29], [e.x + .42, y + .76, e.z + .29], e.health ? rust : navy));
      boxes.push(box([e.x - .31, y + .53, e.z - .32], [e.x + .31, y + .62, e.z - .28], e.health ? amber : concrete));
      if (e.health) boxes.push(box([e.x - .27, y + .76, e.z - .22], [e.x + .27, y + 1.1, e.z + .22], rust));
    }
    for (const item of game.pickups) {
      if (item.used) continue;
      const tint = item.kind === 'health' ? teal : amber;
      boxes.push(box([item.x - .22, item.y, item.z - .2], [item.x + .22, item.y + .33, item.z + .2], navy),
        box([item.x - .2, item.y + .3, item.z - .18], [item.x + .2, item.y + .37, item.z + .18], tint));
    }
    return boxes;
  }

  const api = { createLevel, sceneBoxes };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlaceholderFacility = api;
})(globalThis);
