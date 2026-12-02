// Shared fake KWin for the scratchpad's offline tests: it runs the real
// installed main.js in a vm context. require() it from a *-test.cjs file.
const fs = require("node:fs"), vm = require("node:vm");
const SRC = process.env.SCRATCHPAD_MAIN_JS || require("path").join(__dirname, "../scratchpad/contents/code/main.js");

function signal() { const fns = []; const s = (...a) => fns.forEach(f => f(...a)); s.connect = f => fns.push(f); return s; }

let nextId = 1;
function makeWin(cls, extra = {}) {
    const w = Object.assign({ normalWindow: true, dialog: false, utility: false, transient: false, modal: false,
        popupWindow: false, resourceClass: cls, desktopFileName: cls, pid: 50, deleted: false,
        internalId: "{win-" + (nextId++) + "}",
        skipTaskbar: false, skipSwitcher: false, skipPager: false, keepAbove: false, keepBelow: false,
        noBorder: true, onAllDesktops: false, maximizeMode: 0,
        frameGeometry: { x: 0, y: 0, width: 100, height: 100 } }, extra);
    let minimized = !!extra.minimized; w.minimizedChanged = signal();
    Object.defineProperty(w, "minimized", { get: () => minimized, set: v => { if (v !== minimized) { minimized = v; w.minimizedChanged(); } } });
    // Like KWin: a maximized window keeps the whole work area whatever geometry
    // anyone assigns, so a maximized pad window would ignore the pad layout.
    // KWin emits maximizedAboutToChange synchronously, before the change.
    w.maximizedAboutToChange = signal();
    w.setMaximize = (vertically, horizontally) => {
        w.maximizedAboutToChange((vertically ? 1 : 0) | (horizontally ? 2 : 0));
        w.maximizeMode = (vertically ? 1 : 0) | (horizontally ? 2 : 0);
        if (w.maximizeMode === 3) { w.frameGeometry = { x: 0, y: 0, width: 1000, height: 500 }; }
    };
    for (const s of ["desktopsChanged", "keepAboveChanged", "interactiveMoveResizeStarted", "interactiveMoveResizeFinished", "skipPagerChanged"]) w[s] = signal();
    return w;
}

function setup(windows = [], config = {}) {
    const d1 = { id: "d1", name: "Desktop 1" }, d2 = { id: "d2", name: "Desktop 2" };
    windows.forEach(w => { w.desktops = w.desktops || [d1]; });
    const calls = [], timers = [];
    const ws = { desktops: [d1, d2], currentDesktop: d1, activeScreen: {},
        windowList: () => windows, stackingOrder: windows,
        clientArea: () => ({ x: 0, y: 0, width: 1000, height: 500 }),
        windowAdded: signal(), windowRemoved: signal(), windowActivated: signal(), currentDesktopChanged: signal() };
    // Like KWin: focusing a minimized window unminimizes it.
    let active = null;
    // ...and focusing a window on another desktop switches to that desktop.
    Object.defineProperty(ws, "activeWindow", { get: () => active, set: w => {
        if (w && w.minimized) w.minimized = false;
        if (w && w.desktops && !w.onAllDesktops && w.desktops.indexOf(ws.currentDesktop) === -1) {
            ws.currentDesktop = w.desktops[0]; ws.currentDesktopChanged();
        }
        active = w; } });
    const ctx = { workspace: ws, print() {}, readConfig: (k, d) => (k in config ? config[k] : d),
        registerShortcut: (id, t, key, fn) => { ctx.shortcuts[id] = { key, fn }; }, shortcuts: {},
        callDBus: (svc, path, iface, method, arg) => calls.push(method === "invokeShortcut" ? arg : method + ":" + arg),
        QTimer: function () { this.timeout = { connect: f => (this.f = f) }; this.start = () => timers.push(this.f); } };
    vm.runInNewContext(fs.readFileSync(SRC, "utf8"), ctx);
    const flush = () => { while (timers.length) timers.shift()(); };
    const key = id => { ctx.shortcuts[id].fn(); flush(); };
    const add = w => { w.desktops = w.desktops || [ws.currentDesktop]; windows.push(w); ws.windowAdded(w); flush(); };
    const close = w => { w.deleted = true; windows.splice(windows.indexOf(w), 1); ws.windowRemoved(w); flush(); };
    const goto = d => { ws.currentDesktop = d; ws.currentDesktopChanged(); flush(); };
    // Krohnkite tiles a window that is handed back: it sets the layer and takes
    // the title bar, unless the window is maximized (NativeMaximized) or floats.
    const krohnkiteTiles = w => { if (w.maximizeMode) return false; w.keepBelow = true; w.noBorder = true; return true; };
    return { ws, ctx, calls, key, add, close, goto, flush, krohnkiteTiles, d1, d2 };
}

module.exports = { signal, makeWin, setup, SRC };
