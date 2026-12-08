'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('browser entry presents scene pixels and handles capture, movement, aim settings and reset', () => {
  const base = path.join(__dirname, '..');
  const elements = new Map();
  let frame, pixels;
  function element(id) {
    if (elements.has(id)) return elements.get(id);
    const node = new EventTarget();
    Object.assign(node, { hidden: false, value: '', textContent: '', width: 0, height: 0,
      classList: { toggle() {} } });
    elements.set(id, node);
    return node;
  }
  const document = new EventTarget();
  document.querySelector = selector => element(selector.slice(1));
  document.pointerLockElement = null;
  const canvas = element('surface');
  canvas.getContext = () => ({
    createImageData: (width, height) => ({ data: new Uint8ClampedArray(width * height * 4) }),
    putImageData: image => { pixels = image.data.slice(); }
  });
  canvas.requestPointerLock = () => {
    document.pointerLockElement = canvas;
    document.dispatchEvent(new Event('pointerlockchange'));
  };
  const window = new EventTarget();
  const sandbox = vm.createContext({ document, window, performance: { now: () => 5 },
    requestAnimationFrame: callback => { frame = callback; }, console });
  const files = process.env.CTRL_PACKAGED_HTML
    ? Array.from(fs.readFileSync(process.env.CTRL_PACKAGED_HTML, 'utf8').matchAll(/<script>([\s\S]*?)<\/script>/g), match => match[1])
    : ['gameplay.js', 'level.js', 'render.js', 'browser.js'].map(name => fs.readFileSync(path.join(base, name), 'utf8'));
  assert.equal(files.length, 4);
  files.forEach(code => vm.runInContext(code, sandbox));
  assert.ok(pixels?.some((value, i) => i % 4 !== 3 && value > 120), 'game pixels were not presented');
  function send(target, type, props = {}) {
    target.dispatchEvent(Object.assign(new Event(type, { cancelable: true }), props));
  }
  send(element('start'), 'click');
  assert.equal(document.pointerLockElement, canvas);
  send(window, 'keydown', { code: 'KeyW' });
  send(window, 'keydown', { code: 'F2' });
  send(document, 'mousemove', { movementX: 48, movementY: -22 });
  send(document, 'mousedown', { button: 2 });
  const aim = element('aim-fov');
  aim.value = '34';
  send(aim, 'input');
  for (let i = 0; i <= 72; i++) frame(i * (1000 / 60));
  const diagnostics = element('diagnostics');
  assert.match(diagnostics.textContent, /fov 34\.0/i);
  assert.match(diagnostics.textContent, /z [23]\./i);
  assert.match(diagnostics.textContent, /yaw 6\.9/i);
  send(window, 'keydown', { code: 'KeyR' });
  assert.match(diagnostics.textContent, /z 0\.00/i);
});
