/* Canvas and mouse/keyboard adapter. Gameplay advances in fixed 1/60 s steps. */
(function () {
  'use strict';
  const sim = globalThis.PlaceholderGameplay;
  const level = globalThis.PlaceholderFacility;
  const renderer = globalThis.PlaceholderRenderer;
  const select = id => document.querySelector('#' + id);
  const canvas = select('surface'), overlay = select('overlay'), gate = select('gate');
  const button = select('start'), heading = select('gate-heading'), help = select('gate-help');
  const health = select('health'), ammo = select('ammo'), prompt = select('prompt');
  const reticle = select('reticle'), diagnostics = select('diagnostics'), objective = select('objective');
  const ctx = canvas.getContext('2d', { alpha: false });
  if (!ctx) {
    heading.textContent = 'Canvas unavailable';
    help.textContent = 'Open this build in a browser with Canvas 2D enabled.';
    button.hidden = true;
    return;
  }
  canvas.width = 480;
  canvas.height = 270;
  const surface = renderer.createSurface(canvas.width, canvas.height);
  const image = ctx.createImageData(canvas.width, canvas.height);
  const keys = new Set(), buttons = new Set();
  const gameInputs = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ShiftLeft', 'ShiftRight', 'KeyE', 'KeyR', 'F2']);
  let game = sim.createGame(level.createLevel());
  const settings = game.settings;
  let captured = false, started = false, showDiagnostics = false, interact = false;
  let mouseX = 0, mouseY = 0, previous, accumulator = 0, frameMs = 0;
  const step = 1000 / 60;
  const start = performance.now();
  let firstPresentationMs;

  function clearInput() {
    keys.clear();
    buttons.clear();
    mouseX = mouseY = accumulator = 0;
    interact = false;
  }

  function captureFailed() {
    help.textContent = 'The browser could not capture the mouse. Select the button to retry.';
  }
  function capture() {
    try {
      const result = canvas.requestPointerLock();
      result?.catch(captureFailed);
    } catch {
      captureFailed();
    }
  }
  button.addEventListener('click', capture);
  document.addEventListener('pointerlockerror', captureFailed);
  document.addEventListener('pointerlockchange', () => {
    captured = document.pointerLockElement === canvas;
    clearInput();
    gate.hidden = captured;
    if (captured) started = true;
    if (!captured && started) {
      heading.textContent = 'Annex paused';
      help.textContent = 'Adjust settings below or capture the mouse to continue.';
      button.textContent = 'Capture mouse and resume';
    }
  });
  window.addEventListener('blur', clearInput);
  window.addEventListener('keydown', event => {
    if (event.code === 'F2' && !event.repeat) {
      event.preventDefault();
      showDiagnostics = !showDiagnostics;
      present();
    }
    if (!captured || !gameInputs.has(event.code)) return;
    event.preventDefault();
    keys.add(event.code);
    if (event.repeat) return;
    if (event.code === 'KeyE') interact = true;
    if (event.code === 'KeyR') {
      game = sim.createGame(level.createLevel());
      game.settings = settings;
      present();
    }
  });
  window.addEventListener('keyup', event => keys.delete(event.code));
  document.addEventListener('mousemove', event => {
    if (!captured) return;
    mouseX += event.movementX || 0;
    mouseY += event.movementY || 0;
  });
  document.addEventListener('mousedown', event => { if (captured) buttons.add(event.button); });
  document.addEventListener('mouseup', event => buttons.delete(event.button));
  document.addEventListener('contextmenu', event => { if (captured) event.preventDefault(); });

  for (const [id, field, suffix] of [
    ['sensitivity', 'sensitivity', ''], ['hip-fov', 'hipFov', '°'], ['aim-fov', 'aimFov', '°']
  ]) {
    const input = select(id), value = select(id + '-value');
    value.textContent = settings[field] + suffix;
    input.addEventListener('input', () => {
      settings[field] = Number(input.value);
      value.textContent = input.value + suffix;
      present();
    });
  }

  function present() {
    const p = game.player, view = sim.camera(game);
    image.data.set(renderer.render(surface, level.sceneBoxes(game, view), view));
    ctx.putImageData(image, 0, 0);
    firstPresentationMs ??= performance.now();
    health.textContent = 'Health ' + p.health;
    ammo.textContent = 'Charges ' + p.ammo;
    objective.textContent = !p.health ? 'Drone secured the room · R to reset' :
      !game.enemy.health ? 'Drone disabled · Explore or press R to reset' :
      'Reach the upper room and disable the drone';
    const focused = captured && sim.target(game);
    const info = (game.messageTime > 0 && game.message) || (focused && 'E · ' + focused.id);
    prompt.hidden = !info;
    prompt.textContent = info || '';
    overlay.classList.toggle('hit', game.damageFlash > 0);
    reticle.classList.toggle('aim', p.aim > .4);
    reticle.classList.toggle('shot', game.lastShot?.time > 0);
    diagnostics.hidden = !showDiagnostics;
    if (showDiagnostics) {
      diagnostics.textContent = [
        'frame ' + frameMs.toFixed(1) + ' ms | first canvas ' + firstPresentationMs.toFixed(1) + ' ms | 480×270',
        'x ' + p.x.toFixed(2) + '  y ' + p.y.toFixed(2) + '  z ' + p.z.toFixed(2) +
          '  yaw ' + (p.yaw * 180 / Math.PI).toFixed(1) + '°  pitch ' + (p.pitch * 180 / Math.PI).toFixed(1) + '°',
        'FOV ' + view.fov.toFixed(1) + '° | aim ' + p.aim.toFixed(2) + ' | boom ' + view.distance.toFixed(2) +
          ' m | ' + (p.grounded ? 'grounded' : 'falling') + ' | shots ' + game.shots
      ].join('\n');
    }
  }

  function frame(time) {
    const elapsed = Math.max(0, time - (previous ?? (time - step)));
    previous = time;
    frameMs = frameMs ? frameMs * .9 + elapsed * .1 : elapsed;
    if (captured) {
      accumulator += Math.min(elapsed, 100);
      while (accumulator >= step - 1e-6) {
        sim.tick(game, {
          forward: Number(keys.has('KeyW')) - Number(keys.has('KeyS')),
          right: Number(keys.has('KeyD')) - Number(keys.has('KeyA')),
          run: keys.has('ShiftLeft') || keys.has('ShiftRight'),
          aim: buttons.has(2), fire: buttons.has(0), dx: mouseX, dy: mouseY, interact
        }, 1 / 60);
        mouseX = mouseY = 0;
        interact = false;
        accumulator -= step;
      }
      present();
    }
    requestAnimationFrame(frame);
  }

  present();
  requestAnimationFrame(frame);
})();
