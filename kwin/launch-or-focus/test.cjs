// Offline tests for launch-or-focus: node test.cjs
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const SRC = __dirname + "/contents/code/main.js";

function setup(windows, active, config = {}) {
    const desktops = [{ id: "d1", name: "Desktop 1" }, { id: "d2", name: "Desktop 2" }];
    const calls = [], shortcuts = {};
    const ws = {
        desktops, currentDesktop: desktops[0], activeWindow: active || null,
        windowList: () => windows, stackingOrder: windows,
    };
    const ctx = {
        workspace: ws, print() {},
        readConfig: (k, d) => (k in config ? config[k] : d),
        registerShortcut: (id, title, key, fn) => { shortcuts[id] = { key, fn }; },
        callDBus: (svc, path, iface, method, ...rest) => { calls.push([method, ...rest.filter(a => typeof a !== "function")]); },
        QTimer: function () { this.timeout = { connect: f => (this.f = f) }; this.start = () => this.f(); },
    };
    vm.runInNewContext(fs.readFileSync(SRC, "utf8"), ctx);
    return { ws, calls, shortcuts, desktops };
}
const win = (cls, desk, extra = {}) => Object.assign({ normalWindow: true, resourceClass: cls, desktopFileName: cls, desktops: [desk], minimized: false, skipPager: false, onAllDesktops: false }, extra);

// default keys
{ const { shortcuts } = setup([], null);
  assert.equal(shortcuts.LaunchOrFocus1.key, "Meta+Return");
  assert.equal(shortcuts.LaunchOrFocus2.key, "Meta+B");
  assert.equal(shortcuts.LaunchOrFocus3.key, "Meta+E");
  assert.equal(shortcuts.LaunchOrFocus4.key, "Meta+Alt+B");
  assert.equal(shortcuts.LaunchOrFocus8.key, "");
  assert.equal(shortcuts.LaunchNew1.key, "Meta+Shift+Return");
  assert.equal(shortcuts.LaunchNew2.key, "Meta+Shift+B");
  assert.equal(shortcuts.LaunchNew3.key, "Meta+Shift+E");
  assert.equal(shortcuts.LaunchNew4.key, "Meta+Alt+Shift+B");
  assert.equal(shortcuts.LaunchNew8.key, ""); console.log("PASS default keys"); }

// Shift variant: always a new window, even when the app is running and focused
{ const t = setup([], null); const a = win("org.kde.konsole", t.desktops[0]);
  const t2 = setup([a], a); t2.shortcuts.LaunchNew1.fn();
  assert.deepEqual(t2.calls, [["Launch", "org.kde.konsole"]]); assert.equal(t2.ws.activeWindow, a);
  const t3 = setup([], null); t3.shortcuts.LaunchNew4.fn(); assert.deepEqual(t3.calls, [["Launch", "firefox"]]);
  const t4 = setup([], null, { App6: "" }); t4.shortcuts.LaunchNew6.fn(); assert.equal(t4.calls.length, 0);
  console.log("PASS Shift: new window"); }

// not running -> launch through the helper
{ const { calls, shortcuts } = setup([], null);
  shortcuts.LaunchOrFocus2.fn();
  assert.deepEqual(calls, [["Launch", "chromium"]]); console.log("PASS launches when not running"); }

// running on another desktop, minimized -> switch desktop, restore, focus
{ const d = [{ id: "d1" }, { id: "d2" }];
  const other = win("org.kde.dolphin", null);
  const t = setup([other], null); other.desktops = [t.desktops[1]]; other.minimized = true;
  t.shortcuts.LaunchOrFocus3.fn();
  assert.equal(t.ws.currentDesktop, t.desktops[1]); assert.equal(other.minimized, false);
  assert.equal(t.ws.activeWindow, other); assert.equal(t.calls.length, 0); console.log("PASS focuses on another desktop"); }

// already focused, several windows -> cycles in order, wrapping
{ const t = setup([], null); const a = win("org.kde.konsole", t.desktops[0]), b = win("org.kde.konsole", t.desktops[0]);
  const t2 = setup([a, b], a); t2.shortcuts.LaunchOrFocus1.fn(); assert.equal(t2.ws.activeWindow, b);
  t2.shortcuts.LaunchOrFocus1.fn(); assert.equal(t2.ws.activeWindow, a); console.log("PASS cycles windows"); }

// prefers the most recent window (top of stacking order)
{ const t = setup([], null); const a = win("chromium", t.desktops[0]), b = win("chromium", t.desktops[0]), x = win("other", t.desktops[0]);
  const t2 = setup([a, b, x], x); t2.shortcuts.LaunchOrFocus2.fn(); assert.equal(t2.ws.activeWindow, b); console.log("PASS most recent first"); }

// configured app id + class fallback (Chromium's class differs from its id)
{ const t = setup([], null); const c = win("chromium", t.desktops[0], { desktopFileName: "" });
  const t2 = setup([c], null, { App2: "chromium" }); t2.shortcuts.LaunchOrFocus2.fn(); assert.equal(t2.ws.activeWindow, c);
  const t3 = setup([], null, { App4: "org.kde.kate" }); t3.shortcuts.LaunchOrFocus4.fn(); assert.deepEqual(t3.calls, [["Launch", "org.kde.kate"]]);
  const t4 = setup([], null, { App5: "" }); t4.shortcuts.LaunchOrFocus5.fn(); assert.equal(t4.calls.length, 0); console.log("PASS config + empty slot"); }

// hidden scratchpad window (main or app pad, maybe left on another desktop) ->
// just unhide it: the scratchpad notices and opens that pad here. No desktop switch.
{ const t = setup([], null); const p = win("org.kde.konsole", null, { skipPager: true, minimized: true });
  const t2 = setup([p], null); p.desktops = [t2.desktops[1]]; t2.shortcuts.LaunchOrFocus1.fn();
  assert.equal(t2.calls.length, 0); assert.equal(p.minimized, false); assert.equal(t2.ws.currentDesktop, t2.desktops[0]);
  assert.equal(t2.ws.activeWindow, p); console.log("PASS scratchpad window"); }
