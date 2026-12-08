/* Fixed-step gameplay. World distances are in meters and +Z is forward. */
(function (root) {
  'use strict';
  const radius = .3, bodyHeight = 1.65, stepHeight = .22, epsilon = 1e-6;
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const mix = (a, b, fraction) => a + (b - a) * fraction;

  function movement(right, forward, yaw) {
    const scale = Math.max(1, Math.hypot(right, forward));
    const s = Math.sin(yaw), c = Math.cos(yaw);
    return [(right * c + forward * s) / scale, (forward * c - right * s) / scale];
  }

  function look(view, dx, dy, sensitivity) {
    const yaw = view.yaw + dx * sensitivity;
    return { yaw: Math.atan2(Math.sin(yaw), Math.cos(yaw)),
      pitch: clamp(view.pitch - dy * sensitivity, -1.25, 1.25) };
  }

  function aimBlend(current, aiming, dt) {
    return mix(Number(aiming), current, Math.exp(-11 * dt));
  }

  function createGame(level = {}) {
    return {
      player: { x: 0, y: 0, z: 0, yaw: 0, pitch: 0, aim: 0, vy: 0, grounded: true,
        health: 100, ammo: 8, cooldown: 0, ...(level.spawn ?? {}) },
      settings: { sensitivity: .0025, hipFov: 66, aimFov: 42 },
      solids: level.solids ?? [],
      scenery: level.scenery ?? [],
      doors: (level.doors ?? []).map(door => ({ ...door, open: 0, opening: false })),
      pickups: (level.pickups ?? []).map(pickup => ({ ...pickup, used: false })),
      enemy: level.enemy ? { y: 0, vy: 0, grounded: true, health: 60, cooldown: 0, ...level.enemy } : null,
      shots: 0, lastShot: null, message: '', messageTime: 0, damageFlash: 0
    };
  }

  function doorwayBlock(door) {
    const rise = door.open * (door.max[1] - door.min[1] + .08);
    return { min: [door.min[0], door.min[1] + rise, door.min[2]],
      max: [door.max[0], door.max[1] + rise, door.max[2]], color: door.color };
  }

  function obstacles(game) {
    return game.solids.concat(game.doors.filter(door => door.open < .999).map(doorwayBlock));
  }

  function overlaps(box, x, z, padding = radius) {
    return x + padding > box.min[0] + epsilon && x - padding < box.max[0] - epsilon &&
      z + padding > box.min[2] + epsilon && z - padding < box.max[2] - epsilon;
  }

  function fits(x, y, z, boxes) {
    return boxes.every(box => !overlaps(box, x, z) || box.max[1] <= y + epsilon ||
      box.min[1] >= y + bodyHeight - epsilon);
  }

  function moveBody(body, dx, dz, dt, boxes) {
    for (const [x, z] of [[dx, 0], [0, dz]]) {
      if (!x && !z) continue;
      const nextX = body.x + x, nextZ = body.z + z;
      let nextY = body.y;
      if (body.grounded) {
        for (const box of boxes) {
          if (overlaps(box, nextX, nextZ) && box.max[1] <= body.y + stepHeight + epsilon) {
            nextY = Math.max(nextY, box.max[1]);
          }
        }
      }
      if (fits(nextX, nextY, nextZ, boxes) &&
          (nextY === body.y || fits(body.x, nextY, body.z, boxes))) {
        Object.assign(body, { x: nextX, y: nextY, z: nextZ });
      }
    }
    const oldY = body.y;
    body.vy -= 13 * dt;
    const newY = oldY + body.vy * dt;
    const snap = body.grounded ? stepHeight : 0;
    let ground = -Infinity;
    for (const box of boxes) {
      if (box.max[1] <= oldY + epsilon && overlaps(box, body.x, body.z)) {
        ground = Math.max(ground, box.max[1]);
      }
    }
    body.grounded = ground >= newY - snap;
    body.y = body.grounded ? ground : newY;
    if (body.grounded) body.vy = 0;
  }

  function rayBox(origin, dir, maxDistance, box, margin = 0) {
    let enter = 0, exit = maxDistance;
    for (let axis = 0; axis < 3; axis++) {
      const lo = box.min[axis] - margin, hi = box.max[axis] + margin;
      if (Math.abs(dir[axis]) < epsilon) {
        if (origin[axis] < lo || origin[axis] > hi) return Infinity;
        continue;
      }
      const a = (lo - origin[axis]) / dir[axis], b = (hi - origin[axis]) / dir[axis];
      enter = Math.max(enter, Math.min(a, b));
      exit = Math.min(exit, Math.max(a, b));
      if (enter > exit) return Infinity;
    }
    return enter;
  }

  function raycast(origin, dir, limit, boxes, margin = 0) {
    let nearest = limit;
    for (const box of boxes) nearest = Math.min(nearest, rayBox(origin, dir, nearest, box, margin));
    return nearest;
  }

  function trace(from, to, boxes, margin = 0) {
    const delta = to.map((coordinate, i) => coordinate - from[i]);
    const length = Math.hypot(...delta);
    const direction = delta.map(coordinate => coordinate / Math.max(epsilon, length));
    return { distance: raycast(from, direction, length, boxes, margin), direction, length };
  }

  function forwardVector(yaw, pitch) {
    return [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];
  }

  function eye(player) {
    return [player.x, player.y + 1.44, player.z];
  }

  function camera(game, boxes = obstacles(game)) {
    const p = game.player;
    const anchor = eye(p);
    const forward = forwardVector(p.yaw, p.pitch);
    const shoulder = mix(.38, .83, p.aim), boom = mix(3.25, 1.78, p.aim);
    const desired = [anchor[0] + Math.cos(p.yaw) * shoulder - forward[0] * boom,
      anchor[1] + mix(.41, .07, p.aim) - forward[1] * boom,
      anchor[2] - Math.sin(p.yaw) * shoulder - forward[2] * boom];
    const sweep = trace(anchor, desired, boxes, .13);
    const distance = sweep.distance < sweep.length ? Math.max(0, sweep.distance - .025) : sweep.distance;
    const [x, y, z] = anchor.map((value, i) => value + sweep.direction[i] * distance);
    const focusDistance = mix(8, 3.2, p.aim);
    const sight = anchor.map((value, i) => value + forward[i] * focusDistance - [x, y, z][i]);
    return { x, y, z, distance, yaw: Math.atan2(sight[0], sight[2]),
      pitch: Math.atan2(sight[1], Math.hypot(sight[0], sight[2])),
      fov: mix(game.settings.hipFov, game.settings.aimFov, p.aim) };
  }

  function target(game) {
    const p = game.player;
    if (!p.health) return null;
    const from = eye(p);
    const targets = [
      ...game.doors.map(door => ({ door, id: door.id,
        position: [(door.min[0] + door.max[0]) / 2, door.min[1] + 1.12, (door.min[2] + door.max[2]) / 2] })),
      ...game.pickups.filter(item => !item.used).map(item => ({ item, id: item.id,
        position: [item.x, item.y + .27, item.z] }))
    ];
    let best = null, nearest = 2.05;
    for (const candidate of targets) {
      const boxes = game.solids.concat(game.doors
        .filter(door => door !== candidate.door && door.open < .999).map(doorwayBlock));
      const reach = trace(from, candidate.position, boxes);
      if (reach.length <= nearest && reach.distance >= reach.length - epsilon) {
        best = candidate;
        nearest = reach.length;
      }
    }
    return best;
  }

  function interact(game) {
    const candidate = target(game);
    if (!candidate) return '';
    if (candidate.door) {
      const door = candidate.door;
      door.opening = !door.opening;
      return door.id + (door.opening ? ' opening' : ' closing');
    }
    const item = candidate.item, p = game.player;
    if (item.kind === 'health') {
      if (p.health === 100) return 'Health full';
      p.health = Math.min(100, p.health + item.amount);
    } else {
      p.ammo += item.amount;
    }
    item.used = true;
    return item.id + ' collected';
  }

  function damage(body, amount) {
    body.health = Math.max(0, body.health - Math.max(0, amount));
  }

  function fire(game, boxes) {
    const p = game.player;
    if (p.cooldown > 0) return;
    p.cooldown = .26;
    if (!p.ammo) {
      game.message = 'Out of charges';
      game.messageTime = .7;
      return;
    }
    p.ammo--;
    game.shots++;
    const view = camera(game, boxes);
    const origin = [view.x, view.y, view.z];
    const dir = forwardVector(view.yaw, view.pitch);
    const hitDistance = raycast(origin, dir, 34, boxes);
    const enemy = game.enemy;
    const originAtPlayer = eye(p);
    if (enemy?.health) {
      const enemyBody = { min: [enemy.x - .44, enemy.y, enemy.z - .4],
        max: [enemy.x + .44, enemy.y + 1.7, enemy.z + .4] };
      const enemyDistance = rayBox(origin, dir, hitDistance, enemyBody);
      if (enemyDistance < hitDistance) {
        const enemyPoint = origin.map((value, i) => value + dir[i] * enemyDistance);
        const clear = trace(originAtPlayer, enemyPoint, boxes);
        if (clear.distance >= clear.length - epsilon) {
          damage(enemy, 30);
          game.message = enemy.health ? 'Drone hit' : 'Drone disabled';
          game.messageTime = .8;
        }
      }
    }
    game.lastShot = { time: .09 };
  }

  function updateEnemy(game, boxes, dt) {
    const enemy = game.enemy, p = game.player;
    if (!enemy?.health || enemy.passive || !p.health) return;
    enemy.cooldown = Math.max(0, enemy.cooldown - dt);
    const dx = p.x - enemy.x, dz = p.z - enemy.z, distance = Math.hypot(dx, dz);
    const path = trace([enemy.x, enemy.y + 1.3, enemy.z], eye(p), boxes);
    if (distance > 8 || path.distance < path.length - epsilon) return;
    if (distance > .95) {
      const stride = 1.48 * dt / distance;
      moveBody(enemy, dx * stride, dz * stride, dt, boxes);
    } else if (!enemy.cooldown && Math.abs(enemy.y - p.y) < .65) {
      damage(p, 14);
      enemy.cooldown = .9;
      game.damageFlash = .22;
    }
  }

  function tick(game, input, dt) {
    const p = game.player;
    game.damageFlash = Math.max(0, game.damageFlash - dt);
    game.messageTime = Math.max(0, game.messageTime - dt);
    if (game.lastShot) game.lastShot.time -= dt;
    if (!p.health) return;
    const aiming = Boolean(input.aim);
    Object.assign(p, look(p, input.dx || 0, input.dy || 0, game.settings.sensitivity * (1 - .42 * p.aim)));
    p.aim = aimBlend(p.aim, aiming, dt);
    p.cooldown = Math.max(0, p.cooldown - dt);
    if (input.interact) {
      game.message = interact(game);
      game.messageTime = 1.4;
    }
    for (const door of game.doors) {
      const obstructed = [p, game.enemy].some(body => body?.health &&
        overlaps(door, body.x, body.z, radius + .04) && body.y + bodyHeight > door.min[1]);
      if (door.opening || !obstructed) {
        door.open = clamp(door.open + (door.opening ? 1 : -1) * dt * 1.65, 0, 1);
      }
    }
    const boxes = obstacles(game);
    const [x, z] = movement(input.right || 0, input.forward || 0, p.yaw);
    const speed = mix(input.run && !aiming ? 4.55 : 2.65, 1.58, p.aim);
    moveBody(p, x * speed * dt, z * speed * dt, dt, boxes);
    if (input.fire) fire(game, boxes);
    updateEnemy(game, boxes, dt);
  }

  const api = { movement, look, aimBlend, createGame, camera, doorwayBlock, target, interact, damage, tick };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlaceholderGameplay = api;
})(globalThis);
