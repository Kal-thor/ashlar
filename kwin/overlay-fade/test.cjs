// Offline tests for kwin/overlay-fade: node kwin/overlay-fade/test.cjs
// Loads the real effect in a fake KWin scripted-effect environment and checks which windows it
// grabs (so Scale skips them) and which animations it starts.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const MAIN = __dirname + '/contents/code/main.js';

function signal() {
  const f = []; const s = (...a) => f.slice().forEach(x => x(...a));
  s.connect = x => f.push(x); return s;
}

function setup(config = {}, opts = {}) {
  const calls = [], grabs = new Map();   // window -> Set(role) grabbed by *another* effect
  const effects = { windowAdded: signal(), windowClosed: signal(), hasActiveFullScreenEffect: !!opts.fullScreenEffect };
  const effect = {
    readConfig: (k, d) => (k in config ? config[k] : d), configChanged: signal(),
    grab: (w, role) => {
      if ((grabs.get(w) || new Set()).has(role)) return false;
      calls.push({ fn: 'grab', w, role }); return true;
    },
  };
  let id = 1;
  const ctx = {
    effect, effects, console: { info: () => {} }, print: () => {},
    animate: a => { calls.push({ fn: 'animate', w: a.window, duration: a.duration, anim: JSON.parse(JSON.stringify(a.animations[0])) }); return id++; },
    cancel: i => { calls.push({ fn: 'cancel', id: i }); return true; },
    animationTime: ms => ms,
    Effect: { Opacity: 'Opacity', WindowAddedGrabRole: 'added', WindowClosedGrabRole: 'closed' },
    QEasingCurve: { OutCubic: 'OutCubic', InCubic: 'InCubic' },
  };
  vm.runInNewContext(fs.readFileSync(MAIN, 'utf8'), ctx);
  return { effects, effect, calls, grabs, ctx };
}

const SCREEN = { x: 0, y: 0, width: 1920, height: 1080 };
function win(extra = {}) {
  return Object.assign({
    windowClass: 'qml org.qt-project.qml', caption: 'Theme picker', managed: true, hasDecoration: false,
    popupWindow: false, normalWindow: true, dialog: false, fullScreen: true, visible: true,
    skipsCloseAnimation: false, geometry: { ...SCREEN }, screen: { geometry: SCREEN },
  }, extra);
}

let n = 0;
function test(name, fn) { fn(); n++; console.log('ok', n, name); }

test('overlay open: grabs WindowAddedGrabRole and fades opacity from 0 in 100 ms', () => {
  const t = setup(); const w = win(); t.effects.windowAdded(w);
  assert.deepEqual(t.calls.map(c => c.fn), ['grab', 'animate']);
  assert.equal(t.calls[0].role, 'added');
  assert.deepEqual(t.calls[1].anim, { type: 'Opacity', from: 0 });
  assert.equal(t.calls[1].duration, 100);
});

test('overlay close: grabs WindowClosedGrabRole and fades to 0 in 100 ms', () => {
  const t = setup(); const w = win(); t.effects.windowAdded(w); t.calls.length = 0;
  t.effects.windowClosed(w);
  assert.equal(t.calls[0].fn, 'cancel');               // stops a still-running fade-in
  assert.equal(t.calls[1].fn, 'grab'); assert.equal(t.calls[1].role, 'closed');
  assert.deepEqual(t.calls[2].anim, { type: 'Opacity', to: 0 });
});

test('all four overlays match (fullScreen flag)', () => {
  for (const cap of ['Theme picker', 'Power menu', 'Keyboard shortcuts — cheat sheet', 'Saved setups']) {
    const t = setup(); t.effects.windowAdded(win({ caption: cap }));
    assert.equal(t.calls[0].fn, 'grab', cap);
  }
});

test('screen-covering geometry matches without the fullScreen flag', () => {
  const t = setup(); t.effects.windowAdded(win({ fullScreen: false }));
  assert.equal(t.calls[0].fn, 'grab');
});

test('normal qml windows (not full screen) are left to Scale', () => {
  const t = setup();
  t.effects.windowAdded(win({ fullScreen: false, geometry: { x: 100, y: 100, width: 800, height: 600 } }));
  t.effects.windowAdded(win({ fullScreen: false, geometry: { x: 0, y: 0, width: 1920, height: 1040 } }));
  assert.equal(t.calls.length, 0);
});

test('other apps are never touched, even full screen', () => {
  const t = setup();
  for (const cls of ['konsole org.kde.konsole', 'firefox firefox', 'mpv mpv', 'qml org.qt-project.qml.fake', 'org.qt-project.qml'])
    t.effects.windowAdded(win({ windowClass: cls }));
  // a bare class string equal to ours still matches (resourceName may be empty); the rest must not
  assert.equal(t.calls.filter(c => c.fn === 'grab').length, 1);
  assert.equal(t.calls.find(c => c.fn === 'grab').w.windowClass, 'org.qt-project.qml');
});

test('decorated, popup, unmanaged or non-normal qml windows are skipped', () => {
  const t = setup();
  t.effects.windowAdded(win({ hasDecoration: true }));
  t.effects.windowAdded(win({ popupWindow: true }));
  t.effects.windowAdded(win({ managed: false }));
  t.effects.windowAdded(win({ normalWindow: false }));
  assert.equal(t.calls.length, 0);
});

test('dialog-type overlay is handled (Scale animates dialogs too)', () => {
  const t = setup(); t.effects.windowAdded(win({ normalWindow: false, dialog: true }));
  assert.equal(t.calls[0].fn, 'grab');
});

test('FadeInDuration/FadeOutDuration 0: grab only, no animation (instant)', () => {
  const t = setup({ FadeInDuration: 0, FadeOutDuration: 0 }); const w = win();
  t.effects.windowAdded(w); t.effects.windowClosed(w);
  assert.deepEqual(t.calls.map(c => c.fn + ':' + (c.role || '')), ['grab:added', 'grab:closed']);
});

test('bad config values fall back to defaults; huge values are capped at 1000', () => {
  let t = setup({ FadeInDuration: -5, FadeOutDuration: 'x' }); let w = win();
  t.effects.windowAdded(w); t.effects.windowClosed(w);
  assert.deepEqual(t.calls.filter(c => c.fn === 'animate').map(c => c.duration), [100, 100]);
  t = setup({ FadeInDuration: 99999 }); w = win(); t.effects.windowAdded(w);
  assert.equal(t.calls.find(c => c.fn === 'animate').duration, 1000);
});

test('closed window whose output is gone still fades (remembered from open)', () => {
  const t = setup(); const w = win(); t.effects.windowAdded(w); t.calls.length = 0;
  w.screen = null; w.fullScreen = false;
  t.effects.windowClosed(w);
  assert.ok(t.calls.some(c => c.fn === 'grab' && c.role === 'closed'));
});

test('already grabbed by another effect: no animation of our own', () => {
  const t = setup(); const w = win(); t.grabs.set(w, new Set(['added', 'closed']));
  t.effects.windowAdded(w); t.effects.windowClosed(w);
  assert.equal(t.calls.filter(c => c.fn === 'animate').length, 0);
});

test('full-screen effect active (overview): still grabbed, not animated', () => {
  const t = setup({}, { fullScreenEffect: true }); const w = win();
  t.effects.windowAdded(w); t.effects.windowClosed(w);
  assert.deepEqual(t.calls.map(c => c.fn), ['grab', 'grab']);
});

test('skipsCloseAnimation / invisible: grabbed, not animated', () => {
  const t = setup(); const w = win({ skipsCloseAnimation: true });
  t.effects.windowClosed(w);
  const v = win({ visible: false }); t.effects.windowAdded(v);
  assert.deepEqual(t.calls.map(c => c.fn), ['grab', 'grab']);
});

// ---- menu animation presets drive the dim; the QML side shares the logic ----
function durations(config) {
  const t = setup(config); const w = win(); t.effects.windowAdded(w); t.effects.windowClosed(w);
  return t.calls.filter(c => c.fn === 'animate').map(c => c.duration);
}

test('MenuAnimation absent = the old timing (FadeIn/FadeOutDuration, 100/100)', () => {
  assert.deepEqual(durations({}), [100, 100]);
  assert.deepEqual(durations({ FadeInDuration: 60, FadeOutDuration: 200 }), [60, 200]);
});

test('presets: dim fades at 0.6x the speed, closing 0.7x; legacy keys ignored once a preset is set', () => {
  for (const p of ['fade', 'pop', 'slide', 'drop', 'blades']) {
    assert.deepEqual(durations({ MenuAnimation: p }), [156, 109], p);                       // Normal
    assert.deepEqual(durations({ MenuAnimation: p, MenuSpeed: 'fast' }), [96, 67], p);
    assert.deepEqual(durations({ MenuAnimation: p, MenuSpeed: 'relaxed', FadeInDuration: 5 }), [240, 168], p);
  }
});

test('None: grab only, instant both ways', () => {
  const t = setup({ MenuAnimation: 'none', MenuSpeed: 'relaxed' }); const w = win();
  t.effects.windowAdded(w); t.effects.windowClosed(w);
  assert.deepEqual(t.calls.map(c => c.fn + ':' + (c.role || '')), ['grab:added', 'grab:closed']);
});

test('Custom: CustomDimDuration (bad -> 260, capped 1000), speed ignored', () => {
  assert.deepEqual(durations({ MenuAnimation: 'custom', CustomDimDuration: '300', MenuSpeed: 'fast' }), [300, 210]);
  assert.deepEqual(durations({ MenuAnimation: 'custom', CustomDimDuration: 'x' }), [260, 182]);
  assert.deepEqual(durations({ MenuAnimation: 'custom', CustomDimDuration: 5000 }), [1000, 700]);
  assert.deepEqual(durations({ MenuAnimation: 'custom', CustomDimDuration: 0 }), []);
});

test('unknown preset / speed fall back to Fade / Normal', () => {
  assert.deepEqual(durations({ MenuAnimation: 'wobble', MenuSpeed: 'warp' }), [156, 109]);
  assert.deepEqual(durations({ MenuAnimation: ' Pop ', MenuSpeed: 'FAST' }), [96, 67]);
});

test('configChanged re-reads the keys (KCM Apply: reconfigureEffect)', () => {
  const config = {}; const t = setup(config);
  config.MenuAnimation = 'pop'; config.MenuSpeed = 'relaxed'; t.effect.configChanged();
  const w = win(); t.effects.windowAdded(w);
  assert.equal(t.calls.find(c => c.fn === 'animate').duration, 240);
});

// The shared QML logic (tools/overlay/overlayanim.js)
const SHARED = __dirname + '/../../tools/overlay/overlayanim.js';
const A = (() => {
  const ctx = {}; vm.runInNewContext(fs.readFileSync(SHARED, 'utf8').replace(/^\.pragma library.*$/m, ''), ctx); return ctx;
})();

test('the effect\'s copy of dimDurations is the shared one, verbatim', () => {
  const main = fs.readFileSync(MAIN, 'utf8'), shared = fs.readFileSync(SHARED, 'utf8');
  for (const fn of ['str', 'ms', 'presetOf', 'speedMs', 'closeMs', 'dimDurations']) {
    const re = new RegExp('^function ' + fn + '\\(.*?\\}$', 'ms');
    assert.equal(main.match(re)[0], shared.match(re)[0], fn);
  }
  for (const c of ['PRESETS', 'SPEEDS', 'CLOSE_FACTOR', 'DIM_SHARE', 'LEGACY_MS', 'MAX_MS']) {
    const re = new RegExp('^var ' + c + ' = .*$', 'm');
    assert.equal(main.match(re)[0], shared.match(re)[0], c);
  }
});

test('effect dim == shared plan dim for every preset x speed (factor 1)', () => {
  for (const p of ['', 'fade', 'pop', 'slide', 'drop', 'blades', 'none', 'custom', 'bogus'])
    for (const s of ['', 'fast', 'normal', 'relaxed']) {
      const cfg = { MenuAnimation: p, MenuSpeed: s, CustomDimDuration: 220 };
      const pl = A.plan({ preset: p, speed: s, dimDuration: 220 });
      const want = [pl.dimIn, pl.dimOut].filter(x => x > 0);
      assert.deepEqual(durations(cfg), want, `${p}/${s}`);
    }
});

test('shared plan: card per preset, speeds, close 0.7x, easing mirrored', () => {
  const P = (cfg, o) => A.plan(cfg, o);
  assert.equal(P({}).card, 'static'); assert.equal(P({}).legacy, true); assert.equal(P({}).animated, false);
  assert.equal(P({ preset: 'fade' }).card, 'static');
  assert.equal(P({ preset: 'none' }).closeAnimated, false);
  const ease = { pop: ['OutBack', 'InBack'], slide: ['OutQuint', 'InQuint'], drop: ['OutBack', 'InBack'] };
  for (const c of ['pop', 'slide', 'drop']) {
    const pl = P({ preset: c, speed: 'relaxed' });
    assert.deepEqual([pl.card, pl.cardIn, pl.cardOut, pl.dimIn, pl.dimOut, pl.easing, pl.closeEasing],
                     [c, 400, 280, 240, 168, ...ease[c]]);
  }
  const side = P({ preset: 'blades' });                              // other menus slide in from the side
  assert.deepEqual([side.card, side.cardIn, side.easing], ['side', 390, 'OutCubic']);
  assert.equal(A.cardDx(side, 0, 1000), 600); assert.equal(A.cardDx(side, 1, 1000), 0);
  assert.equal(A.cardDx(P({ preset: 'pop' }), 0, 1000), 0);
  assert.equal(P({ preset: 'custom', cardStyle: 'side' }).card, 'side');
  const sw = P({ preset: 'blades', speed: 'fast' }, { sweep: true });
  assert.deepEqual([sw.card, sw.cardIn, sw.cardOut, sw.easing, sw.closeDim], ['sweep', 320, 224, 'Linear', 224]);
  const cu = P({ preset: 'custom', cardStyle: 'slide', cardDuration: 400, easing: 'OutBack', dimDuration: 90 });
  assert.deepEqual([cu.card, cu.cardIn, cu.cardOut, cu.easing, cu.closeEasing, cu.dimIn, cu.dimOut],
                   ['slide', 400, 280, 'OutBack', 'InBack', 90, 63]);
  assert.equal(P({ preset: 'custom', cardStyle: 'zoom', easing: 'Bounce' }).card, 'pop');
  assert.equal(P({ preset: 'custom', easing: 'Bounce' }).easing, 'OutCubic');
  assert.equal(P({ preset: 'custom', cardStyle: 'fade', cardDuration: 0 }).animated, false);
});

test('shared plan: Plasma animation factor scales (0 = instant, battery saver)', () => {
  const half = A.plan({ preset: 'pop', speed: 'normal', factor: 0.5 });
  assert.deepEqual([half.cardIn, half.cardOut, half.dimOut], [130, 91, 55]);
  const zero = A.plan({ preset: 'slide', factor: 0 });
  assert.deepEqual([zero.cardIn, zero.cardOut, zero.animated, zero.closeAnimated], [0, 0, false, false]);
  assert.equal(A.plan({ preset: 'pop', factor: 'junk' }).cardIn, 260);
});

test('shared card values: start and end states', () => {
  const pop = A.plan({ preset: 'pop' }), up = A.plan({ preset: 'slide' }), drop = A.plan({ preset: 'drop' });
  assert.equal(A.cardScale(pop, 0), 0.82); assert.equal(A.cardScale(pop, 1), 1); assert.equal(A.cardOpacity(pop, 0), 0);
  assert.equal(A.cardDy(up, 0, 1000), 120); assert.equal(A.cardDy(up, 1, 1000), 0);
  assert.equal(A.cardDy(drop, 0, 1000), -120); assert.equal(A.cardScale(up, 0), 1);
  assert.equal(A.cardOpacity(pop, 1.08), 1);                         // OutBack overshoot: opacity clamped
  const st = A.plan({}); assert.equal(A.cardOpacity(st, 0), 1); assert.equal(A.cardScale(st, 0), 1);
});

test('blades sweep: staggered, all in place at 1, all off to the right at 0', () => {
  const n = 7, W = 1000;
  for (let k = 0; k < n; k++) {
    assert.equal(A.bladeState(1, k, n, W).dx, 0); assert.equal(A.bladeState(1, k, n, W).opacity, 1);
    assert.equal(A.bladeState(0, k, n, W).dx, 1000); assert.equal(A.bladeState(0, k, n, W).opacity, 0);
  }
  const mid = [...Array(n).keys()].map(k => A.bladeState(0.3, k, n, W).dx);
  for (let k = 1; k < n; k++) assert.ok(mid[k] >= mid[k - 1], 'later blades never lead');
  assert.ok(mid[0] < mid[3] && mid[3] < mid[5], 'later blades lag behind');
  assert.equal(A.bladeState(0.5, 0, 1, W).t, 0.5);
});

console.log(`${n} tests passed`);

test('ease(): every curve goes 0 -> 1, Out curves front-loaded, OutBack overshoots (clock driver)', () => {
  for (const n of ['OutCubic', 'OutBack', 'OutQuint', 'InCubic', 'InQuint', 'InBack', 'Linear', 'bogus']) {
    assert.ok(Math.abs(A.ease(n, 0)) < 1e-9, n); assert.ok(Math.abs(A.ease(n, 1) - 1) < 1e-9, n);
  }
  assert.ok(A.ease('OutCubic', 0.2) > 0.4); assert.ok(A.ease('OutQuint', 0.2) > 0.6);
  assert.ok(A.ease('InCubic', 0.2) < 0.02); assert.ok(Math.max(...[0.6, 0.7, 0.8].map(t => A.ease('OutBack', t))) > 1);
  assert.equal(A.ease('Linear', 2), 1);
});
