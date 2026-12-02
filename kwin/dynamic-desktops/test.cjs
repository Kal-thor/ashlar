// Offline tests for dynamic desktops: node test.cjs
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const SRC = __dirname + "/contents/code/main.js";

function signal() { const fns = []; const s = (...a) => fns.forEach(f => f(...a)); s.connect = f => fns.push(f); return s; }
function setup(n, windows = [], config = {}, current = 0) {
    const timers = [], invoked = [], shortcuts = {};
    const mk = i => ({ id: "d" + i + "-" + Math.random(), name: "Desktop " + (i + 1) });
    const ws = {
        desktops: Array.from({ length: n }, (_, i) => mk(i)),
        windowAdded: signal(), windowRemoved: signal(), currentDesktopChanged: signal(), desktopsChanged: signal(),
        windowList: () => windows, activeWindow: null,
        createDesktop(pos, name) { ws.desktops.splice(pos, 0, { id: "new" + Math.random(), name }); },
        removeDesktop(d) { ws.desktops.splice(ws.desktops.indexOf(d), 1); },
    };
    ws.currentDesktop = ws.desktops[current];
    const ctx = {
        workspace: ws, print() {}, readConfig: (k, d) => (k in config ? config[k] : d),
        registerShortcut: (id, t, key, fn) => (shortcuts[id] = { key, fn }),
        callDBus: (s, p, i, m, arg) => invoked.push(arg),
        QTimer: function () { this.timeout = { connect: f => (this.f = f) }; this.start = () => timers.push(this.f); this.stop = () => {}; },
    };
    // windows sit on desktops by index; resolve to the objects
    windows.forEach(w => { w.desktops = (w.on || []).map(i => ws.desktops[i]); w.desktopsChanged = signal(); });
    vm.runInNewContext(fs.readFileSync(SRC, "utf8"), ctx);
    const flush = () => { while (timers.length) timers.shift()(); };
    flush();
    return { ws, flush, shortcuts, invoked, names: () => ws.desktops.map(d => d.name) };
}
const win = (on, extra = {}) => Object.assign({ normalWindow: true, skipPager: false, onAllDesktops: false, deleted: false, minimized: false, on }, extra);

{ const t = setup(5, [win([0])]);
  assert.equal(t.ws.desktops.length, 2, "1 used + 1 spare"); console.log("PASS empty desktops at the end go; one spare stays"); }

{ const t = setup(5, [win([0]), win([3])]);
  assert.equal(t.ws.desktops.length, 5, "desktop 4 used -> keep 1-4 + spare 5");
  assert.deepEqual(t.names(), ["Desktop 1", "Desktop 2", "Desktop 3", "Desktop 4", "Desktop 5"]);
  console.log("PASS empty ones in the middle stay, so numbers never shift"); }

{ const t = setup(2, [win([0]), win([1])]);
  assert.equal(t.ws.desktops.length, 3); assert.equal(t.ws.desktops[2].name, "Desktop 3");
  console.log("PASS using the spare adds a new spare"); }

{ const t = setup(5, [win([0])], {}, 3);
  assert.equal(t.ws.desktops.length, 4, "never removes the desktop you're on"); console.log("PASS the current desktop is never removed"); }

{ const t = setup(5, [win([0]), win([4], { skipPager: true }), win([4], { onAllDesktops: true, on: [] })]);
  assert.equal(t.ws.desktops.length, 2); console.log("PASS scratchpad and all-desktop windows don't keep a desktop"); }

{ const t = setup(5, [win([0]), win([2], { minimized: true })]);
  assert.equal(t.ws.desktops.length, 4); console.log("PASS minimized windows still count"); }

{ const t = setup(5, [win([0])], { MinDesktops: 4 });
  assert.equal(t.ws.desktops.length, 4); console.log("PASS keep-at-least setting"); }

{ const t = setup(5, [win([0])], { Dynamic: false });
  assert.equal(t.ws.desktops.length, 5); console.log("PASS switched off: nothing is added or removed"); }

{ const t = setup(2, [win([0])]);
  assert.equal(t.shortcuts.DynamicDesktop7.key, "Meta+7");
  t.shortcuts.DynamicDesktop7.fn(); t.flush();
  assert.ok(t.ws.desktops.length >= 7); assert.equal(t.ws.currentDesktop, t.ws.desktops[6]);
  console.log("PASS Meta+7 creates desktops up to 7 and switches"); }

{ const t = setup(2, [win([0])]);
  t.shortcuts.DynamicMoveFollow6.fn(); assert.ok(t.ws.desktops.length >= 6);
  assert.deepEqual(t.invoked, ["WindowToDesktopFollow6"]);
  t.shortcuts.DynamicMove8.fn(); assert.ok(t.ws.desktops.length >= 8);
  assert.deepEqual(t.invoked, ["WindowToDesktopFollow6", "Window to Desktop 8"]);
  console.log("PASS move keys create the desktop first, then hand over to the usual move"); }

{ const t = setup(5, [win([0])], { Dynamic: false });
  t.shortcuts.DynamicDesktop3.fn(); assert.equal(t.ws.currentDesktop, t.ws.desktops[2]);
  console.log("PASS keys still work when the dynamic part is off"); }

{ const t = setup(3, [win([0]), win([2])]);
  const w = t.ws.windowList()[1]; w.desktops = [t.ws.desktops[0]]; w.desktopsChanged(); t.flush();
  assert.equal(t.ws.desktops.length, 2); console.log("PASS moving the last window off a desktop removes it"); }
