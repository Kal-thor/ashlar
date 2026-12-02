// Offline tests for kwin/inactive-opacity: node kwin/inactive-opacity/test.cjs
// Loads the real effect in a fake KWin scripted-effect environment and records
// every set()/animate()/cancel() call.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const MAIN = __dirname + '/contents/code/main.js';

function signal() {
  const f = []; const s = (...a) => f.slice().forEach(x => x(...a));
  s.connect = x => f.push(x); s.disconnect = x => { const i = f.indexOf(x); if (i >= 0) f.splice(i, 1); };
  return s;
}

let nextId = 1;
function setup(config = {}, windows = []) {
  const calls = [], live = new Map();   // id -> {window, to}
  const effects = {
    activeWindow: null, stackingOrder: windows,
    windowAdded: signal(), windowClosed: signal(), windowActivated: signal(), desktopChanged: signal(),
    addRepaintFull: () => calls.push({ fn: 'repaint' }),
  };
  const effect = { readConfig: (k, d) => (k in config ? config[k] : d), configChanged: signal(), animationEnded: signal() };
  const anim = fn => args => {
    const id = nextId++; const to = args.animations[0].to; const from = args.animations[0].from;
    calls.push({ fn, id, window: args.window, to, from, duration: args.duration, keepAlive: args.keepAlive });
    if (fn === 'set') live.set(id, { window: args.window, to });
    return id;
  };
  const ctx = {
    effect, effects, print: () => {},
    set: anim('set'), animate: anim('animate'),
    cancel: id => { calls.push({ fn: 'cancel', id }); return live.delete(id); },
    redirect: () => false, retarget: () => false,
    animationTime: ms => ms,
    Effect: { Opacity: 'Opacity', Generic: 'Generic' },
    QEasingCurve: { InOutSine: 'InOutSine', OutCubic: 'OutCubic' },
  };
  vm.runInNewContext(fs.readFileSync(MAIN, 'utf8'), ctx);
  // opacity the effect currently holds on a window (1 = untouched)
  const held = w => { let o = 1; for (const a of live.values()) if (a.window === w) o = a.to; return o; };
  return { effects, effect, calls, live, held, clear() { calls.length = 0; },
    activate(w) { effects.activeWindow = w; effects.windowActivated(w); },
    add(w) { windows.push(w); effects.windowAdded(w); } };
}

function win(extra = {}) {
  return Object.assign({
    normalWindow: true, dialog: false, utility: false, managed: true, deleted: false, visible: true,
    minimized: false, onCurrentDesktop: true, fullScreen: false, keepAbove: false, skipSwitcher: false, onAllDesktops: false,
    popupWindow: false, desktopWindow: false, dock: false, notification: false, criticalNotification: false,
    onScreenDisplay: false, splash: false, tooltip: false, lockScreen: false, appletPopup: false, outline: false,
    windowClass: 'konsole org.kde.konsole', caption: 'Test', opacity: 1,
    windowFullScreenChanged: signal(), windowKeepAboveChanged: signal(), minimizedChanged: signal(),
    windowOpacityChanged: signal(), windowDesktopsChanged: signal(),
  }, extra);
}

// ---- basic behaviour ----------------------------------------------------------
{
  const a = win({ caption: 'A' }), b = win({ caption: 'B' });
  const t = setup({}, [a, b]); t.activate(a);
  assert.equal(t.held(a), 1, 'the focused window stays opaque');
  assert.equal(t.held(b), 0.9, 'an unfocused window goes to the default 90%');
  console.log('PASS default: unfocused 90%, focused opaque');
}
{
  const a = win({ caption: 'A' }), b = win({ caption: 'B' });
  const t = setup({ FadeDuration: 200 }, [a, b]); t.activate(a); t.clear();
  t.activate(b);
  assert.equal(t.held(a), 0.9, 'the window that lost focus fades out');
  assert.equal(t.held(b), 1, 'the window that got focus is opaque again');
  const back = t.calls.find(c => c.fn === 'animate' && c.window === b);
  assert.ok(back && back.from === 0.9 && back.duration === 200, 'focus gain fades back from 90% over FadeDuration');
  const out = t.calls.find(c => c.fn === 'set' && c.window === a);
  assert.equal(out.duration, 200, 'focus loss fades over FadeDuration');
  console.log('PASS focus switch: fades out/in over FadeDuration');
}
{
  const a = win(), b = win();
  const t = setup({ FadeDuration: 0 }, [a, b]); t.activate(a);
  assert.ok(t.calls.filter(c => c.fn === 'set').every(c => c.duration >= 1), 'duration 0 becomes instant (1 ms), never 0');
  console.log('PASS fade 0 is instant');
}
{
  const a = win(), b = win();
  const t = setup({ Opacity: 80 }, [a, b]); t.activate(a);
  assert.equal(t.held(b), 0.8);
  const u = setup({ Opacity: 100 }, [a, b]); u.activate(a);
  assert.equal(u.calls.filter(c => c.fn === 'set').length, 0, '100% does nothing');
  const v = setup({ Opacity: 3 }, [win(), win()]); v.activate(v.effects.stackingOrder[0]);
  assert.equal(v.held(v.effects.stackingOrder[1]), 0.1, 'clamped to at least 10% so nothing vanishes');
  console.log('PASS custom opacity, 100% inert, clamp to 10%');
}
{
  const a = win(), b = win();
  const cfg = { Opacity: 90 }; const t = setup(cfg, [a, b]); t.activate(a);
  cfg.Opacity = 75; t.effect.configChanged();
  assert.equal(t.held(b), 0.75, 'reconfigure applies the new opacity live');
  cfg.Opacity = 100; t.effect.configChanged();
  assert.equal(t.held(b), 1, 'reconfigure to 100% restores every window');
  assert.equal(t.live.size, 0, 'no animation left behind');
  console.log('PASS reconfigure re-applies and 100% restores exactly');
}

// ---- exclusions -----------------------------------------------------------------
const excluded = [
  ['fullscreen', { fullScreen: true }],
  ['picture-in-picture', { caption: 'Picture-in-Picture' }],
  ['picture in picture (firefox)', { caption: 'Picture in picture' }],
  ['scratchpad / app pad', { keepAbove: true, skipSwitcher: true }],
  ['pinned / always on top', { keepAbove: true, onAllDesktops: true }],
  ['panel', { normalWindow: false, dock: true }],
  ['desktop', { normalWindow: false, desktopWindow: true }],
  ['notification', { normalWindow: false, notification: true }],
  ['critical notification', { normalWindow: false, criticalNotification: true }],
  ['OSD', { normalWindow: false, onScreenDisplay: true }],
  ['popup', { popupWindow: true }],
  ['applet popup', { appletPopup: true }],
  ['unmanaged', { managed: false }],
  ['lock screen', { lockScreen: true }],
  ['splash', { normalWindow: false, splash: true }],
  ['tooltip/menu (not normal/dialog)', { normalWindow: false }],
  ['minimized', { minimized: true }],
  ['cheat sheet / setup picker', { windowClass: 'cheatsheet org.qt-project.qml' }],
  ['krunner', { windowClass: 'krunner org.kde.krunner' }],
  ['mpv (default list)', { windowClass: 'mpv mpv' }],
  ['vlc (default list)', { windowClass: 'vlc vlc' }],
  ['explicit per-app opacity', { opacity: 0.85 }],
];
for (const [name, props] of excluded) {
  const a = win(), b = win(props);
  const t = setup({}, [a, b]); t.activate(a);
  assert.equal(t.held(b), 1, name + ' must stay opaque');
}
console.log('PASS exclusions: ' + excluded.map(e => e[0]).join(', '));
{
  const a = win(), d = win({ normalWindow: false, dialog: true });
  const t = setup({}, [a, d]); t.activate(a);
  assert.equal(t.held(d), 0.9, 'inactive dialogs are included');
  console.log('PASS dialogs included');
}
{
  const a = win(), p = win({ keepAbove: true });
  const t = setup({ KeepAboveOpaque: false }, [a, p]); t.activate(a);
  assert.equal(t.held(p), 0.9, 'pinned/on-top windows can be included');
  const pad = win({ keepAbove: true, skipSwitcher: true }), pip = win({ keepAbove: true, caption: 'Picture-in-Picture' });
  const u = setup({ KeepAboveOpaque: false }, [a, pad, pip]); u.activate(a);
  assert.equal(u.held(pad), 1, 'pads stay opaque regardless');
  assert.equal(u.held(pip), 1, 'PiP stays opaque regardless');
  console.log('PASS KeepAboveOpaque=false includes pins but never pads/PiP');
}
{
  const a = win(), b = win({ windowClass: 'chromium Chromium' }), c = win({ windowClass: 'mpv mpv' });
  const t = setup({ ExcludeClasses: ' Chromium , foo' }, [a, b, c]); t.activate(a);
  assert.equal(t.held(b), 1, 'user list matches resourceClass case-insensitively, trims spaces');
  assert.equal(t.held(c), 0.9, 'a user list replaces the default list');
  const u = setup({ ExcludeClasses: 'org.kde' }, [a, win()]); u.activate(a);
  assert.equal(u.held(u.effects.stackingOrder[1]), 0.9, 'whole tokens only, no substring matches');
  console.log('PASS user class list');
}

// ---- state changes ----------------------------------------------------------------
{
  const a = win(), b = win();
  const t = setup({}, [a, b]); t.activate(a);
  b.fullScreen = true; b.windowFullScreenChanged(b);
  assert.equal(t.held(b), 1, 'going fullscreen while unfocused restores it');
  b.fullScreen = false; b.windowFullScreenChanged(b);
  assert.equal(t.held(b), 0.9, 'leaving fullscreen makes it translucent again');
  b.keepAbove = true; b.skipSwitcher = true; b.windowKeepAboveChanged(b);
  assert.equal(t.held(b), 1, 'sent to the scratchpad: opaque');
  b.keepAbove = false; b.skipSwitcher = false; b.windowKeepAboveChanged(b);
  b.caption = 'Picture-in-Picture'; b.keepAbove = true; b.windowKeepAboveChanged(b);
  assert.equal(t.held(b), 1, 'PiP whose caption arrived late is caught on keepAbove change');
  console.log('PASS fullscreen / pad / late PiP caption are re-evaluated');
}
{
  const a = win(), b = win();
  const t = setup({}, [a, b]); t.activate(a);
  b.opacity = 0.8; b.windowOpacityChanged(b, 1, 0.8);
  assert.equal(t.held(b), 1, 'an opacity rule appearing removes our opacity');
  b.opacity = 1; b.windowOpacityChanged(b, 0.8, 1);
  assert.equal(t.held(b), 1, 'a window that ever had its own opacity is left alone (opacityactive-only rules)');
  const c = win(), d = win();
  const u = setup({}, [d]); u.activate(d); u.add(c);
  assert.equal(u.held(c), 0.9);
  u.activate(c); c.opacity = 0.85; c.windowOpacityChanged(c, 1, 0.85);   // rule: opacityactive=85
  u.activate(d); c.opacity = 1; c.windowOpacityChanged(c, 0.85, 1);
  assert.equal(u.held(c), 1, 'an active-only opacity rule (seen while focused) also opts the window out');
  console.log('PASS explicit per-app opacity is never multiplied');
}
{
  const a = win(), b = win();
  const t = setup({}, [a]); t.activate(a);
  t.add(b);
  assert.equal(t.held(b), 0.9, 'a new window that does not take focus is translucent');
  const c = win(); t.add(c); t.activate(c);
  assert.equal(t.held(c), 1, 'a new window that takes focus is opaque');
  c.minimized = true; c.minimizedChanged(c);
  assert.equal(t.held(c), 1, 'minimizing drops our animation');
  t.activate(b);
  assert.equal(t.held(a), 0.9);
  t.effects.windowClosed(a);
  assert.equal(t.held(a), 1, 'closing cancels our animation (a set() must never keep a closed window painted)');
  assert.ok(t.calls.filter(c => c.fn === 'set').every(c => c.keepAlive === false), 'set() uses keepAlive: false');
  console.log('PASS new, minimized and closed windows');
}
{
  const a = win(), b = win();
  const t = setup({}, [a, b]); t.activate(a);
  t.activate(null);
  assert.equal(t.held(a), 0.9, 'no active window (desktop clicked): previous one fades');
  t.activate(b);
  assert.equal(t.held(b), 1);
  console.log('PASS null activation');
}
{
  const a = win(), b = win();
  const t = setup({}, [a, b]); t.activate(a);
  const sets = t.calls.filter(c => c.fn === 'set').length;
  t.effects.desktopChanged(); t.activate(a);
  assert.equal(t.calls.filter(c => c.fn === 'set').length, sets, 'unchanged windows get no new animation (no repaint churn)');
  console.log('PASS idempotent: no new animations when nothing changed');
}
{
  // KWin's AnimationEffect force-paints any window holding an animation, even on
  // another desktop: a held set() made other desktops' windows show through.
  const a = win(), b = win(), other = win({ visible: false, onCurrentDesktop: false });
  const t = setup({}, [a, b, other]); t.activate(a);
  assert.equal(t.held(other), 1, 'a window on another desktop holds no animation');
  t.clear();
  b.visible = false; b.onCurrentDesktop = false; t.effects.desktopChanged();
  assert.equal(t.held(b), 1, 'switching away cancels the animation of windows left behind');
  assert.equal(t.calls.filter(c => c.fn === 'animate' && c.window === b).length, 0, 'and does not fade them (that would paint them too)');
  b.visible = true; b.onCurrentDesktop = true; t.effects.desktopChanged();
  assert.equal(t.held(b), 0.9, 'coming back re-applies it');
  b.visible = false; b.onCurrentDesktop = false; b.windowDesktopsChanged(b);
  assert.equal(t.held(b), 1, 'a window moved to another desktop is released at once');
  console.log('PASS windows off the current desktop never hold an animation');
}
