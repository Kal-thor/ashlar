// Offline tests for kwin/float-memory (node test.cjs).
// A fake KWin window + workspace, and a fake Krohnkite that follows the real
// script.js order: construct (records frameGeometry and the layer flags), decide
// (skipPager floats), commit (layer first, then geometry), THEN bind skipPagerChanged.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "contents/ui/logic.js"), "utf8");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(src, ctx);
const L = ctx;

let failures = 0, passes = 0;
function check(name, cond, detail) {
    if (cond) { passes++; console.log("PASS " + name); }
    else { failures++; console.log("FAIL " + name + (detail !== undefined ? " :: " + JSON.stringify(detail) : "")); }
}

class Sig {
    constructor() { this.fns = []; }
    connect(f) { this.fns.push(f); }
    disconnect(f) { this.fns = this.fns.filter(x => x !== f); }
    emit(...a) { for (const f of this.fns.slice()) f(...a); }
}

let nextId = 1;
const SCREEN = { x: 0, y: 0, width: 1920, height: 1080 };
const AREA = { x: 0, y: 0, width: 1920, height: 1050 };   // panel at the bottom
const SIGNALS = ["keepBelowChanged", "keepAboveChanged", "skipPagerChanged", "skipSwitcherChanged",
    "skipTaskbarChanged", "frameGeometryChanged", "fullScreenChanged", "maximizedChanged",
    "desktopsChanged", "minimizedChanged", "captionChanged", "interactiveMoveResizeFinished"];

function makeWindow(o) {
    o = o || {};
    const w = {
        internalId: "{w" + (nextId++) + "}", resourceClass: o.cls || "org.kde.konsole",
        resourceName: o.name || o.cls || "konsole", desktopFileName: o.app === undefined ? (o.cls || "org.kde.konsole") : o.app,
        normalWindow: o.normal !== false, transient: !!o.transient, dialog: !!o.dialog, utility: !!o.utility,
        splash: false, specialWindow: false, modal: false, popupWindow: false, resizeable: o.resizeable !== false,
        pid: 1234, maxSize: o.maxSize || { width: 16777215, height: 16777215 }, move: false, resize: false,
        deleted: false, offDesktop: !!o.offDesktop, maximizeMode: o.max || 0,
    };
    const st = { keepBelow: !!o.keepBelow, keepAbove: !!o.keepAbove, skipPager: !!o.skipPager,
        skipSwitcher: !!o.skipSwitcher, skipTaskbar: !!o.skipTaskbar, fullScreen: !!o.fullScreen,
        onAllDesktops: !!o.all, minimized: false, caption: o.caption || "~ : bash",
        frameGeometry: Object.assign({ x: 100, y: 100, width: 800, height: 500 }, o.geom || {}) };
    for (const s of SIGNALS) w[s] = new Sig();
    w.history = [];   // every geometry assignment, in order
    function prop(name, sig, onSet) {
        Object.defineProperty(w, name, {
            get() { return name === "frameGeometry" ? Object.assign({}, st[name]) : st[name]; },
            set(v) {
                if (name === "frameGeometry") {
                    v = { x: v.x, y: v.y, width: v.width, height: v.height };
                    w.history.push(Object.assign({}, v));
                    const old = st.frameGeometry;
                    st.frameGeometry = v;
                    if (old.x !== v.x || old.y !== v.y || old.width !== v.width || old.height !== v.height) w[sig].emit();
                    return;
                }
                if (st[name] === v) return;
                st[name] = v;
                if (onSet) onSet(v);
                w[sig].emit();
            }
        });
    }
    // KWin keeps above/below exclusive.
    prop("keepBelow", "keepBelowChanged", v => { if (v && st.keepAbove) { st.keepAbove = false; w.keepAboveChanged.emit(); } });
    prop("keepAbove", "keepAboveChanged", v => { if (v && st.keepBelow) { st.keepBelow = false; w.keepBelowChanged.emit(); } });
    prop("skipPager", "skipPagerChanged");
    prop("skipSwitcher", "skipSwitcherChanged");
    prop("skipTaskbar", "skipTaskbarChanged");
    prop("fullScreen", "fullScreenChanged");
    prop("onAllDesktops", "desktopsChanged");
    prop("minimized", "minimizedChanged");
    prop("caption", "captionChanged");
    prop("frameGeometry", "frameGeometryChanged");
    return w;
}

function makeWorkspace() {
    return { windowAdded: new Sig(), windowRemoved: new Sig(), windows: [] };
}

// Fake Krohnkite (the parts float-memory relies on).
function makeKrohnkite(ws, opts) {
    opts = opts || {};
    const k = { events: [], states: new Map(), managed: [], rules: opts.rules || [] };
    const tileRect = { x: 10, y: 10, width: 947, height: 1030 };
    function ruleFloats(w) { return k.rules.indexOf(w.resourceClass) !== -1; }
    function commitFloat(w, d) {
        w.keepAbove = false; w.keepBelow = false;   // layer 1, before the geometry
        w.frameGeometry = d.floatGeometry;
        k.events.push("float:" + w.internalId);
    }
    function commitTile(w) {
        w.keepBelow = true;
        w.frameGeometry = tileRect;
        k.events.push("tile:" + w.internalId);
    }
    function decide(w, d) {
        if (w.skipPager || ruleFloats(w)) {
            if (d.state !== "Floating") { d.state = "Floating"; commitFloat(w, d); }
        } else if (d.state !== "Tiled") { d.state = "Tiled"; commitTile(w); }
    }
    k.add = function (w) {
        if (!w.normalWindow || w.maximizeMode > 0) return;
        const g = w.frameGeometry;
        const d = { state: "Undecided", belowOriginal: w.keepBelow, aboveOriginal: w.keepAbove,
            floatGeometry: { x: Math.round(SCREEN.width / 2 - g.width / 2), y: Math.round(SCREEN.height / 2 - g.height / 2),
                width: g.width, height: g.height } };
        k.states.set(w, d); k.managed.push(w);
        if (!w.offDesktop) decide(w, d);          // arrange only touches visible windows
        w.skipPagerChanged.connect(() => {       // _bindWindowEvents, after the commit
            if (w.skipPager) {
                if (d.state !== "Floating") { d.state = "Floating"; if (!w.offDesktop) commitFloat(w, d); }
            } else {
                d.state = "Undecided";
                if (!w.offDesktop) decide(w, d);
            }
        });
    };
    k.toggle = function (w) {
        const d = k.states.get(w);
        if (d.state === "Floating") { d.floatGeometry = w.frameGeometry; d.state = "Tiled"; commitTile(w); }
        else { d.state = "Floating"; commitFloat(w, d); }
    };
    k.reload = function () {   // driver dispose + new driver: every window re-decided
        k.managed.forEach(w => { const d = k.states.get(w); w.keepBelow = d.belowOriginal; w.keepAbove = d.aboveOriginal; });
        const all = k.managed.slice(); k.managed = []; k.states = new Map();
        all.forEach(w => { const d = { state: "Undecided", belowOriginal: w.keepBelow, aboveOriginal: w.keepAbove,
            floatGeometry: w.frameGeometry }; k.states.set(w, d); k.managed.push(w); decide(w, d); });
    };
    k.connect = () => ws.windowAdded.connect(k.add);
    return k;
}

function makeEnv(cfg, opts) {
    opts = opts || {};
    const env = {
        clock: 1000000, queue: [], logs: [], saves: { urgent: 0, lazy: 0 }, stored: opts.stored || "",
        cfg: Object.assign({}, cfg || {}), pad: false,
        now() { return env.clock; },
        readConfig(k, d) { return k in env.cfg ? env.cfg[k] : d; },
        later(fn) { env.queue.push(fn); },
        flush() { let n = 0; while (env.queue.length && n++ < 100) env.queue.shift()(); },
        log(m) { env.logs.push(m); },
        area() { return Object.assign({}, AREA); },
        onCurrentDesktop(w) { return !w.offDesktop; },
        padShown() { return env.pad; },
        requestSave(urgent) { if (urgent) env.saves.urgent++; else env.saves.lazy++; },
        load() { return env.stored; },
        store(text) { env.stored = text; },
    };
    return env;
}

function setup(cfg, opts) {
    opts = opts || {};
    const ws = makeWorkspace();
    const env = makeEnv(cfg, opts);
    const ctl = L.createController(env);
    const kk = makeKrohnkite(ws, opts);
    if (opts.krohnkiteFirst) kk.connect();
    ws.windowAdded.connect(w => ctl.windowAdded(w));
    if (!opts.krohnkiteFirst) kk.connect();
    ws.windowRemoved.connect(w => ctl.windowRemoved(w));
    ctl.start(opts.existing || []);
    const open = (o) => { const w = makeWindow(o); ws.windows.push(w); ws.windowAdded.emit(w); return w; };
    const close = (w) => { ws.windows = ws.windows.filter(x => x !== w); ws.windowRemoved.emit(w); w.deleted = true; };
    return { ws, env, ctl, kk, open, close };
}

function stored(entries) { return JSON.stringify(entries); }
const KONSOLE_FLOAT = { "org.kde.konsole": { cls: "org.kde.konsole", app: "org.kde.konsole", x: 300, y: 200, w: 900, h: 600, t: 5 } };

// ---- pure helpers -----------------------------------------------------------
check("parseFloatRules: class, title, f=false, comments", (() => {
    const r = L.parseFloatRules("# c\norg.kde.kate:\n:[Picture-in-Picture]:\nfoo,bar:Title:f=false\n\nbad:a:b:c");
    return r.length === 3 && r[0].classes[0] === "org.kde.kate" && r[1].title === "[Picture-in-Picture]"
        && r[2].classes.length === 2 && r[2].title === "Title";
})());
check("ruleMatches: exact class is case-insensitive, [x] is a substring, title must match",
    L.ruleMatches(L.parseFloatRules("Org.KDE.Kate:"), "org.kde.kate", "kate", "x")
    && L.ruleMatches(L.parseFloatRules(":[picture-in]:"), "firefox", "firefox", "Picture-in-Picture")
    && !L.ruleMatches(L.parseFloatRules("firefox:[Extension]:"), "firefox", "firefox", "Mozilla Firefox"));
check("clampRect keeps the window inside the work area",
    JSON.stringify(L.clampRect({ x: 1800, y: 900, w: 900, h: 600 }, AREA)) === JSON.stringify({ x: 1020, y: 450, width: 900, height: 600 })
    && JSON.stringify(L.clampRect({ x: -50, y: -50, w: 3000, h: 2000 }, AREA)) === JSON.stringify({ x: 0, y: 0, width: 1920, height: 1050 }));
check("appKey prefers the desktop file id, then the class",
    L.appKey({ desktopFileName: "org.kde.kwrite", resourceClass: "kwrite" }) === "org.kde.kwrite"
    && L.appKey({ desktopFileName: "", resourceClass: "Chromium" }) === "chromium");

// ---- opening a remembered app -------------------------------------------------
(() => {
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    const w = t.open({});
    t.env.flush();
    check("remembered app: Krohnkite never tiles it", !t.kk.events.some(e => e.startsWith("tile:")), t.kk.events);
    check("remembered app: Krohnkite's own state is Floating", t.kk.states.get(w).state === "Floating", t.kk.states.get(w).state);
    check("remembered app: no skip-pager or below flag left behind", !w.skipPager && !w.keepBelow && !w.keepAbove,
        [w.skipPager, w.keepBelow, w.keepAbove]);
    const g = w.frameGeometry;
    check("remembered app: opens at the remembered geometry", g.x === 300 && g.y === 200 && g.width === 900 && g.height === 600, g);
    check("remembered app: the last geometry assignment is ours (after Krohnkite's centring)",
        JSON.stringify(w.history[w.history.length - 1]) === JSON.stringify({ x: 300, y: 200, width: 900, height: 600 }), w.history);
    check("remembered app: never assigned a tile geometry", !w.history.some(h => h.width === 947 && h.height === 1030), w.history);
    t.env.clock += 2000; t.kk.toggle(w); t.env.flush();   // a Meta+T after the window settled
    check("remembered app: Meta+T still tiles it (Krohnkite state was real)", w.keepBelow && t.kk.states.get(w).state === "Tiled");
    check("tiling it by Meta+T forgets the app", !t.ctl.entries()["org.kde.konsole"], t.ctl.entries());
})();
(() => {
    // Krohnkite's float commit moves the window (KWin applies a move at once): placing it
    // right there, still inside windowAdded, means no frame is painted at the old spot.
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    const w = t.open({});
    const g = w.frameGeometry;
    check("remembered app: placed inside Krohnkite's commit, before any timer", g.x === 300 && g.y === 200 && g.width === 900, g);
    t.env.flush();
})();
(() => {
    const t = setup({}, { stored: stored({ "org.kde.konsole": Object.assign({}, KONSOLE_FLOAT["org.kde.konsole"], { x: 1700, y: 900 }) }) });
    const w = t.open({}); t.env.flush();
    const g = w.frameGeometry;
    check("remembered geometry is clamped to the current work area", g.x === 1020 && g.y === 450 && g.width === 900, g);
})();
(() => {
    const t = setup({ RememberGeometry: false }, { stored: stored(KONSOLE_FLOAT) });
    const w = t.open({ geom: { width: 700, height: 400 } }); t.env.flush();
    const g = w.frameGeometry;
    check("RememberGeometry off: floats, at Krohnkite's centred native size", !w.keepBelow && g.width === 700 && g.x === 610 && g.y === 340, g);
})();
(() => {
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    const w = t.open({ cls: "org.kde.kwrite" }); t.env.flush();
    check("unknown app: tiled as usual, flags untouched", w.keepBelow && !w.skipPager && t.kk.events[0] === "tile:" + w.internalId, t.kk.events);
})();

// ---- explicit rules and ignored windows win ----------------------------------------
(() => {
    const cases = [
        ["RuledClasses (app-rules)", { RuledClasses: JSON.stringify(["org.kde.konsole"]) }, {}],
        ["FloatRules class rule", { FloatRules: "org.kde.konsole:f=false" }, {}],
        ["FloatRules title rule", { FloatRules: "konsole:[special]:" }, { caption: "a special one" }],
        ["dialog", {}, { dialog: true }],
        ["transient", {}, { transient: true }],
        ["utility", {}, { utility: true }],
        ["not resizeable", {}, { resizeable: false }],
        ["org.qt-project.qml (cheat sheet, power menu, picker)", {}, { cls: "org.qt-project.qml", app: "" }],
        ["picture-in-picture caption", {}, { caption: "Picture-in-Picture" }],
        ["keep above (pin, rule)", {}, { keepAbove: true }],
        ["all desktops (pin, PiP)", {}, { all: true }],
        ["scratchpad flags", {}, { skipSwitcher: true, skipTaskbar: true, skipPager: true }],
        ["fullscreen", {}, { fullScreen: true }],
        ["maximized", {}, { max: 3 }],
        ["off the current desktop", {}, { offDesktop: true }],
    ];
    for (const [name, cfg, o] of cases) {
        const store = {}; store[L.appKey({ desktopFileName: o.app === undefined ? (o.cls || "org.kde.konsole") : o.app, resourceClass: o.cls || "org.kde.konsole" })] =
            Object.assign({}, KONSOLE_FLOAT["org.kde.konsole"]);
        const t = setup(cfg, { stored: stored(store) });
        const before = { sp: !!o.skipPager, below: false };
        const w = t.open(o); t.env.flush();
        check("not armed: " + name, !t.env.logs.some(l => l.indexOf("opens floating") !== -1) && w.skipPager === before.sp,
            { logs: t.env.logs, sp: w.skipPager });
    }
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    t.env.pad = true;
    const w = t.open({}); t.env.flush();
    check("not armed while the scratchpad is shown", !t.env.logs.some(l => l.indexOf("opens floating") !== -1) && !w.skipPager);
})();
(() => {
    const t = setup({}, { stored: stored(KONSOLE_FLOAT), krohnkiteFirst: true });
    const w = t.open({}); t.env.flush();
    check("wrong handler order: left as Krohnkite tiled it, no flags left", w.keepBelow && !w.skipPager, [w.keepBelow, w.skipPager]);
    check("wrong handler order: logged", t.env.logs.some(l => /order/.test(l)), t.env.logs);
})();
(() => {
    // The scratchpad claims the window after we armed it (app-pad launch).
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    t.ws.windowAdded.fns.splice(1, 0, (w) => {   // between float-memory and Krohnkite
        w.skipTaskbar = true; w.skipSwitcher = true; w.skipPager = true; w.keepBelow = false; w.keepAbove = true;
    });
    const w = t.open({}); t.env.flush();
    check("scratchpad claim during arming: its skip-pager flag stays", w.skipPager && w.skipSwitcher, [w.skipPager, w.skipSwitcher]);
})();
(() => {
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    const w = t.open({ offDesktop: false });
    // Simulate Krohnkite not committing (e.g. moved to another desktop before Krohnkite's arrange).
    const t2 = setup({}, { stored: stored(KONSOLE_FLOAT) });
    t2.ws.windowAdded.fns.splice(1, 0, (x) => { x.offDesktop = true; });
    const w2 = t2.open({}); t2.env.flush();
    check("fallback: Krohnkite never committed, so both flags are given back", !w2.skipPager && !w2.keepBelow, [w2.skipPager, w2.keepBelow]);
    t.env.flush();
})();

// ---- recording ------------------------------------------------------------------
(() => {
    const t = setup({});
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    t.kk.toggle(w); t.env.flush();
    const e = t.ctl.entries()["org.kde.konsole"];
    check("Meta+T float is remembered with the floating geometry", e && e.x === w.frameGeometry.x && e.w === w.frameGeometry.width, e);
    check("a state change asks for a prompt save", t.env.saves.urgent >= 1, t.env.saves);
    w.frameGeometry = { x: 50, y: 60, width: 1000, height: 700 }; t.env.flush();
    const e2 = t.ctl.entries()["org.kde.konsole"];
    check("moving/resizing the floating window updates the geometry (lazy save)", e2.x === 50 && e2.h === 700 && t.env.saves.lazy >= 1, [e2, t.env.saves]);
    t.env.clock += 3000; t.kk.toggle(w); t.env.flush();
    check("Meta+T back to tiled forgets the app", !t.ctl.entries()["org.kde.konsole"]);
})();
(() => {
    const t = setup({});
    const w = t.open({}); t.env.flush();
    check("a new window's first tiling is not a toggle", !t.ctl.entries()["org.kde.konsole"] && t.env.saves.urgent === 0, t.ctl.entries());
    t.env.clock += 3000; t.ctl.configChanged(); t.env.clock += 100; t.kk.toggle(w); t.env.flush();
    check("flips right after a KWin reconfigure (Krohnkite reload) are ignored", !t.ctl.entries()["org.kde.konsole"]);
})();
(() => {
    const t = setup({}, { stored: stored(KONSOLE_FLOAT) });
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    t.ctl.configChanged(); t.env.clock += 100; t.kk.reload(); t.env.flush(); t.env.clock += 5000;
    check("a Krohnkite reload that retiles it keeps the memory", !!t.ctl.entries()["org.kde.konsole"], t.ctl.entries());
    t.close(w); t.env.flush();
    check("...and closing it (tiled by the reload, floating by intent) keeps the app floating", !!t.ctl.entries()["org.kde.konsole"]);
})();
(() => {
    const t = setup({});
    const a = t.open({}), b = t.open({ cls: "org.kde.kwrite" }); t.env.flush(); t.env.clock += 3000;
    t.kk.toggle(a); t.kk.toggle(b); t.env.flush();   // same tick: Float All / Floating layout
    check("two windows flipping in the same tick are not recorded", Object.keys(t.ctl.entries()).length === 0, t.ctl.entries());
})();
(() => {
    const t = setup({});
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    w.skipPager = true; w.keepAbove = true; w.onAllDesktops = true; t.env.flush();   // pin
    t.env.clock += 3000;
    w.skipPager = false; w.keepAbove = false; w.onAllDesktops = false; t.env.flush(); // unpin
    check("pin and unpin are not recorded", Object.keys(t.ctl.entries()).length === 0 && t.env.saves.urgent === 0, [t.ctl.entries(), t.env.saves]);
    t.env.clock += 3000; w.fullScreen = true; w.keepBelow = false; t.env.flush();
    t.env.clock += 3000; w.fullScreen = false; w.keepBelow = true; t.env.flush();
    check("fullscreen and back is not recorded", Object.keys(t.ctl.entries()).length === 0);
})();
(() => {
    const t = setup({});
    const w = t.open({ maxSize: { width: 400, height: 300 } }); t.env.flush(); t.env.clock += 3000;
    t.kk.toggle(w); t.env.flush();
    check("a window with a small maximum size (Krohnkite may float it by itself) is not recorded", Object.keys(t.ctl.entries()).length === 0);
})();
(() => {
    const t = setup({});
    const a = t.open({}), b = t.open({}); t.env.flush(); t.env.clock += 3000;
    t.kk.toggle(a); t.env.flush(); t.env.clock += 3000;
    t.close(b); t.env.flush();
    check("closing a tiled window that isn't the app's last keeps the memory", !!t.ctl.entries()["org.kde.konsole"]);
    a.frameGeometry = { x: 70, y: 80, width: 640, height: 480 }; t.env.clock += 3000;
    t.close(a); t.env.flush();
    const e = t.ctl.entries()["org.kde.konsole"];
    check("closing the app's last window floating remembers it, with its final geometry", e && e.x === 70 && e.w === 640, e);
    const c = t.open({}); t.env.flush(); t.env.clock += 3000;
    check("...and the next window opens floating there", !c.keepBelow && c.frameGeometry.x === 70 && c.frameGeometry.width === 640, c.frameGeometry);
    t.kk.toggle(c); t.env.flush(); t.env.clock += 3000; t.kk.toggle(c); t.env.flush(); t.env.clock += 3000;  // float again by hand
    t.kk.toggle(c); t.env.flush(); t.env.clock += 3000;   // tiled
    t.close(c); t.env.flush();
    check("closing the app's last window tiled forgets it", !t.ctl.entries()["org.kde.konsole"], t.ctl.entries());
})();
(() => {
    const t = setup({});
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    t.ctl.configChanged(); t.env.clock += 50; t.kk.toggle(w); t.env.flush();   // floated by a suppressed event
    t.env.clock += 5000; t.close(w); t.env.flush();
    check("a window floating for a reason we didn't count isn't remembered at close", !t.ctl.entries()["org.kde.konsole"]);
})();

(() => {
    // Moving a floating window to another desktop: Krohnkite re-decides it (onDesktopsChanged
    // -> Undecided) and tiles it, a little later than the desktop change itself.
    const t = setup({});
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    t.kk.toggle(w); t.env.flush(); t.env.clock += 3000;
    w.desktopsChanged.emit(); t.env.clock += 200; w.keepBelow = true; t.env.flush();
    check("Krohnkite retiling a window moved to another desktop is not recorded", !!t.ctl.entries()["org.kde.konsole"], t.ctl.entries());
})();
(() => {
    const t = setup({});
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    t.kk.toggle(w); t.env.flush();
    const g = Object.assign({}, w.frameGeometry); t.env.clock += 3000;
    w.skipTaskbar = true; w.skipSwitcher = true; w.skipPager = true; w.keepAbove = true; t.env.flush();  // into the pad
    t.env.clock += 3000; w.frameGeometry = { x: 29, y: 16, width: 1862, height: 1018 }; t.env.flush();  // pad layout
    t.env.clock += 3000; t.close(w); t.env.flush();
    const e = t.ctl.entries()["org.kde.konsole"];
    check("scratchpad moves are not recorded: closing it in the pad keeps the last own floating geometry",
        e && e.x === g.x && e.w === g.width, [e, g]);
})();
(() => {
    const t = setup({});
    const w = t.open({}); t.env.flush(); t.env.clock += 3000;
    w.skipTaskbar = true; w.skipSwitcher = true; w.skipPager = true; w.keepAbove = true; t.env.flush();
    t.env.clock += 3000;
    w.skipTaskbar = false; w.skipSwitcher = false; w.skipPager = false; w.keepAbove = false; t.env.flush();
    check("into the scratchpad and out again is not recorded", Object.keys(t.ctl.entries()).length === 0 && t.env.saves.urgent === 0,
        [t.ctl.entries(), t.env.saves]);
})();

// ---- forget + persistence -----------------------------------------------------------
(() => {
    const two = Object.assign({}, KONSOLE_FLOAT, { "org.kde.kwrite": { cls: "org.kde.kwrite", app: "org.kde.kwrite", x: 1, y: 2, w: 300, h: 300, t: 50 } });
    const t = setup({}, { stored: stored(two) });
    check("loads remembered apps from the state file", Object.keys(t.ctl.entries()).length === 2);
    t.env.cfg.Forget = JSON.stringify({ "org.kde.konsole": 10 });
    t.ctl.configChanged(); t.env.flush();
    check("Forget removes that app (recorded before the forget time)", !t.ctl.entries()["org.kde.konsole"] && !!t.ctl.entries()["org.kde.kwrite"]);
    check("Forget saves at once", JSON.parse(t.env.stored)["org.kde.konsole"] === undefined, t.env.stored);
    t.env.cfg.ForgetAllBefore = 100;
    t.ctl.configChanged(); t.env.flush();
    check("Forget all removes everything recorded before it", Object.keys(t.ctl.entries()).length === 0);
    const w = t.open({}); t.env.flush(); t.env.clock += 3000; t.kk.toggle(w); t.env.flush();
    t.ctl.configChanged(); t.env.flush();
    check("an app remembered after the forget time survives later reloads", !!t.ctl.entries()["org.kde.konsole"]);
})();
(() => {
    const t = setup({}, { stored: "not json" });
    check("a broken state file starts empty instead of failing", Object.keys(t.ctl.entries()).length === 0);
})();
(() => {
    const t = setup({});
    let n = 0; for (const f of t.ws.windowAdded.fns) n++;
    const w = t.open({}); t.env.flush();
    const conns = SIGNALS.reduce((s, k) => s + w[k].fns.length, 0);
    check("watches a window with a handful of connections (cost stays per event)", conns <= 12, conns);
    t.close(w); t.env.flush();
    check("forgets closed windows (no leak)", t.ctl.trackedCount() === 0, t.ctl.trackedCount());
})();

console.log(`\n${passes} passed, ${failures} failed`);
process.exit(failures ? 1 : 0);
