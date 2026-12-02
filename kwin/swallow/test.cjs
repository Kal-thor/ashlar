// Offline tests for terminal swallowing: node test.cjs
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const SRC = __dirname + "/contents/code/main.js";

function setup(units, config = {}) {
    const handlers = { added: [], removed: [], activated: [] }, timers = [];
    const desk = { id: "d5" };
    const ws = {
        currentDesktop: desk, activeWindow: null, windowList: () => [],
        windowAdded: { connect: f => handlers.added.push(f) },
        windowRemoved: { connect: f => handlers.removed.push(f) },
        windowActivated: { connect: f => handlers.activated.push(f) },
    };
    const ctx = {
        workspace: ws, print() {},
        readConfig: (k, d) => (k in config ? config[k] : d),
        callDBus: (svc, path, iface, method, arg, cb) => { assert.equal(method, "UnitOfPid"); cb(units[arg] || ""); },
        QTimer: function () { this.timeout = { connect: f => (this.f = f) }; this.start = () => timers.push(this.f); },
    };
    vm.runInNewContext(fs.readFileSync(SRC, "utf8"), ctx);
    const flush = () => { while (timers.length) timers.shift()(); };
    const add = w => { handlers.added.forEach(f => f(w)); flush(); };
    const remove = w => { w.deleted = true; handlers.removed.forEach(f => f(w)); flush(); };
    const activate = w => { ws.activeWindow = w; handlers.activated.forEach(f => f(w)); };
    return { ws, add, remove, activate, desk };
}
const win = (cls, pid, extra = {}) => Object.assign({ normalWindow: true, transient: false, dialog: false, resourceClass: cls, pid, minimized: false, skipPager: false, deleted: false }, extra);
const SCOPE = "app-org.kde.konsole-100.scope";

{ const t = setup({ 100: SCOPE, 200: SCOPE });
  const term = win("org.kde.konsole", 100); t.activate(term);
  const app = win("org.kde.kwrite", 200); t.add(app);
  assert.equal(term.minimized, true, "terminal hidden"); assert.equal(t.ws.activeWindow, app, "app focused");
  t.remove(app);
  assert.equal(term.minimized, false, "terminal back"); assert.equal(t.ws.activeWindow, term, "terminal focused");
  console.log("PASS app started from the focused terminal swallows it, closing brings it back"); }

{ const t = setup({ 100: SCOPE, 200: "app-org.kde.kwrite-200.scope" });
  const term = win("org.kde.konsole", 100); t.activate(term);
  t.add(win("org.kde.kwrite", 200)); assert.equal(term.minimized, false);
  console.log("PASS app started elsewhere (own scope) doesn't swallow"); }

{ const t = setup({ 100: SCOPE, 200: SCOPE });
  const term = win("org.kde.konsole", 100); t.activate(term);
  t.add(win("org.kde.konsole", 200)); assert.equal(term.minimized, false, "new terminal window");
  t.add(win("org.kde.kwrite", 200, { dialog: true })); assert.equal(term.minimized, false, "dialog");
  t.add(win("org.kde.kwrite", 200, { transient: true })); assert.equal(term.minimized, false, "transient");
  console.log("PASS terminals, dialogs and transients never swallow"); }

{ const t = setup({ 100: SCOPE, 200: SCOPE }, { Exceptions: "org.kde.kwrite, mpv" });
  const term = win("org.kde.konsole", 100); t.activate(term);
  t.add(win("org.kde.kwrite", 200)); assert.equal(term.minimized, false);
  console.log("PASS exception list"); }

{ const t = setup({ 100: SCOPE, 200: SCOPE });
  const term = win("org.kde.konsole", 100, { skipPager: true }); t.activate(term);
  t.add(win("org.kde.kwrite", 200)); assert.equal(term.minimized, false);
  console.log("PASS terminal in the scratchpad isn't swallowed"); }

{ const t = setup({ 100: "session-2.scope", 200: "session-2.scope" });
  const term = win("org.kde.konsole", 100); t.activate(term);
  t.add(win("org.kde.kwrite", 200)); assert.equal(term.minimized, false);
  console.log("PASS shared non-app scope isn't proof of a terminal launch"); }

{ const t = setup({ 100: SCOPE, 200: SCOPE });
  const term = win("org.kde.konsole", 100); t.activate(term);
  const app = win("org.kde.kwrite", 200); t.add(app);
  t.remove(term); t.remove(app); assert.equal(term.minimized, true, "closed terminal untouched");
  console.log("PASS terminal closed while swallowed: nothing to restore"); }

{ const t = setup({ 100: SCOPE, 200: SCOPE, 300: SCOPE });
  const term = win("org.kde.konsole", 100); t.activate(term);
  const a = win("org.kde.kwrite", 200); t.add(a);
  const b = win("mpv", 300); t.add(b);
  t.remove(a); assert.equal(term.minimized, false, "comes back after the app that swallowed it");
  console.log("PASS a second app doesn't re-swallow a hidden terminal"); }
