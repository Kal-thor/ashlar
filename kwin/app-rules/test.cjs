// Offline tests for the app-rules KWin script: node test.cjs
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const SRC = __dirname + "/contents/code/main.js";

function signal() { const fns = []; const s = (...a) => fns.forEach(f => f(...a)); s.connect = f => fns.push(f); return s; }

function setup({ desktops = 2, current = 0, windows = [], config = {} } = {}) {
    const timers = [], calls = [], shortcuts = {};
    const ws = {
        desktops: Array.from({ length: desktops }, (_, i) => ({ id: "d" + i, name: "Desktop " + (i + 1) })),
        windowAdded: signal(), windowRemoved: signal(),
        windowList: () => windows, activeWindow: null,
        createDesktop(pos, name) { ws.desktops.splice(pos, 0, { id: "new" + pos, name }); },
        clientArea: () => ({ x: 0, y: 30, width: 1920, height: 1050 }),
    };
    ws.currentDesktop = ws.desktops[current];
    windows.forEach(w => (w.desktops = (w.on || [0]).map(i => ws.desktops[i])));
    const ctx = {
        workspace: ws, print() {}, // KWin JS does not expose bare area enum names.
        readConfig: (k, d) => (k in config ? (typeof config[k] === "string" ? config[k] : JSON.stringify(config[k])) : d),
        registerShortcut: (id, title, key, fn) => (shortcuts[id] = { title, key, fn }),
        callDBus: (...a) => calls.push(a.slice(3)),
        QTimer: function () { this.timeout = { connect: f => (this.f = f) }; this.start = () => timers.push(this.f); },
    };
    vm.runInNewContext(fs.readFileSync(SRC, "utf8"), ctx);
    const add = w => { w.desktops = w.desktops || [ws.currentDesktop]; windows.push(w); ws.windowAdded(w); };
    const flush = () => { while (timers.length) timers.shift()(); };
    return { ws, calls, shortcuts, add, flush, at: w => Array.from(w.desktops, d => ws.desktops.indexOf(d) + 1), plain: o => JSON.parse(JSON.stringify(o)) };
}
const win = (cls, extra = {}) => Object.assign({ resourceClass: cls, resourceName: cls, desktopFileName: cls, normalWindow: true,
    transient: false, dialog: false, skipPager: false, deleted: false, frameGeometry: { x: 0, y: 0, width: 100, height: 100 } }, extra);

const timersRestore = [];
const RULES = [{ app: "discord", cls: "discord", desktop: 3, sizePercent: 0 },
               { app: "org.kde.kcalc", cls: "org.kde.kcalc", desktop: 0, sizePercent: 50 }];

{ const t = setup({ config: { Rules: RULES } });
  const w = win("discord"); t.add(w);
  assert.deepEqual(t.at(w), [3]); assert.equal(t.ws.desktops.length, 3);
  assert.equal(t.ws.currentDesktop, t.ws.desktops[2]); assert.equal(t.ws.activeWindow, w);
  console.log("PASS rule: opens on desktop 3 (made if needed) and you follow it"); }

{ const t = setup({ config: { Rules: RULES } });
  const w = win("discord", { transient: true }); t.add(w);
  assert.deepEqual(t.at(w), [1]); console.log("PASS rule: dialogs/transients are left alone"); }

{ const t = setup({ config: { Rules: RULES } });
  const w = win("org.kde.kcalc"); t.add(w); t.flush();
  assert.deepEqual(t.plain(w.frameGeometry), { x: 480, y: 293, width: 960, height: 525 });
  assert.deepEqual(t.at(w), [1]); console.log("PASS rule: centred at 50% of the work area"); }

{ const t = setup({ config: { Rules: RULES } });
  // Like KWin: unmaximizing restores the old geometry afterwards, over anything set meanwhile.
  const w = win("org.kde.kcalc", { maximizeMode: 3, maximizedChanged: signal() });
  w.setMaximize = (v, h) => { w.maximizeMode = (v ? 1 : 0) | (h ? 2 : 0);
      if (!w.maximizeMode) { timersRestore.push(() => { w.frameGeometry = { x: 0, y: 0, width: 640, height: 508 }; }); } };
  t.add(w); timersRestore.splice(0).forEach(f => f()); t.flush();
  assert.equal(w.maximizeMode, 0); assert.equal(t.plain(w.frameGeometry).width, 960);
  // ...and the app maximizes itself a moment later: centred again.
  w.maximizeMode = 3; w.maximizedChanged(); timersRestore.splice(0).forEach(f => f()); t.flush();
  assert.equal(w.maximizeMode, 0); assert.deepEqual(t.plain(w.frameGeometry), { x: 480, y: 293, width: 960, height: 525 });
  console.log("PASS rule: an app that (re)maximizes itself is unmaximized, then centred once KWin has restored it"); }

{ const t = setup({ config: { Rules: RULES } });
  const w = win("firefox"); t.add(w); t.flush();
  assert.deepEqual(t.at(w), [1]); assert.equal(t.ws.currentDesktop, t.ws.desktops[0]);
  console.log("PASS rule: other apps untouched"); }

const SETUPS = [{ name: "Work", apps: [{ app: "chromium", cls: "chromium", desktop: 2, count: 1 },
                                      { app: "org.kde.konsole", cls: "org.kde.konsole", desktop: 4, count: 2 }] }];

{ const t = setup({ config: { Setups: SETUPS } });
  assert.equal(t.shortcuts.SetupPicker.key, "Meta+O");
  assert.equal(t.shortcuts.SetupLoad1.key, "");
  assert.match(t.shortcuts.SetupLoad1.title, /Load setup 1/);
  console.log("PASS keys: Meta+O picker, Load setup N actions without keys"); }

{ const chrome = win("chromium", { on: [0] }), other = win("firefox", { on: [0] });
  const t = setup({ config: { Setups: SETUPS }, windows: [chrome, other] });
  t.shortcuts.SetupLoad1.fn();
  assert.deepEqual(t.at(chrome), [2]); assert.deepEqual(t.at(other), [1]);
  assert.equal(t.ws.desktops.length, 4);
  assert.deepEqual(t.calls.map(c => c[0] + ":" + c[1]), ["Launch:org.kde.konsole", "Launch:org.kde.konsole"]);
  assert.equal(t.ws.currentDesktop, t.ws.desktops[0]);
  console.log("PASS setup: moves what's open, launches what's missing, leaves others, doesn't switch desktop");
  const k1 = win("org.kde.konsole"), k2 = win("org.kde.konsole"), k3 = win("org.kde.konsole");
  t.add(k1); t.add(k2); t.add(k3);
  assert.deepEqual([t.at(k1), t.at(k2), t.at(k3)], [[4], [4], [1]]);
  assert.equal(t.ws.currentDesktop, t.ws.desktops[0]);
  console.log("PASS setup: launched windows go to their desktop, extras stay put"); }

{ const t = setup({ config: { Setups: SETUPS, Rules: [{ app: "chromium", cls: "chromium", desktop: 5, sizePercent: 0 }] } });
  t.shortcuts.SetupLoad1.fn(); const c = win("chromium"); t.add(c);
  assert.deepEqual(t.at(c), [2]); assert.equal(t.ws.currentDesktop, t.ws.desktops[0]);
  console.log("PASS setup placement wins over a rule while loading"); }

{ const padded = win("chromium", { skipPager: true });
  const t = setup({ config: { Setups: SETUPS }, windows: [padded] });
  t.shortcuts.SetupLoad1.fn();
  assert.deepEqual(t.at(padded), [1]); assert.ok(t.calls.some(c => c[1] === "chromium"));
  console.log("PASS setup: scratchpad windows aren't taken"); }

{ const t = setup({ config: { Setups: SETUPS } });
  t.shortcuts.SetupLoad5.fn(); assert.equal(t.calls.length, 0);
  t.shortcuts.SetupPicker.fn(); assert.deepEqual(t.plain(t.calls[0].slice(0, 1)), ["PickSetup"]);
  console.log("PASS missing setup is a no-op; picker asks the helper"); }
