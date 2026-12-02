// Float memory: the logic, free of KWin and QML so node can test it (test.cjs).
// main.qml imports this file and passes in an `env` with the few things that need
// KWin: the clock, config, timers, the work area, the state file and logging.
//
// What it does
//   - Remembers, per app (desktop file id, else class), whether you last had it
//     floating or tiled, and the floating geometry.
//   - A window of an app remembered as floating is made to float BEFORE Krohnkite
//     tiles it, so there is never a tiled frame: in windowAdded (this handler runs
//     ahead of Krohnkite's, see ashlar-login-order) it sets skipPager, which
//     Krohnkite floats on sight (floatSkipPagerWindows), plus keepBelow as a
//     marker. Krohnkite's float commit clears the layer flags (keepBelow) and only
//     THEN binds its skipPagerChanged handler, so clearing skipPager from inside
//     our keepBelowChanged handler leaves Krohnkite's state Floating and the
//     window back to normal flags. The remembered geometry is applied one tick
//     later (Krohnkite's commit puts a just-mapped window where it opened).
//   - Only user-intended flips count: Meta+T / dragging. Ignored: the first
//     decision for a new window, flips right after a reconfigure (Krohnkite
//     reloads and re-decides everything), several windows flipping together
//     (Float All, layout changes), and flips while or just after the window is
//     in the scratchpad, pinned, on all desktops, fullscreen/filled, maximized or
//     moved to another desktop.

var SETTLE_MS = 1000;   // after a window opens, Krohnkite's first decision isn't yours
var QUIET_MS = 1500;    // after a reconfigure (Krohnkite reloads 100 ms later)
var SPECIAL_MS = 600;   // after a pad/pin/fullscreen/desktop change
var REASSERT_MS = 250;  // Krohnkite's float commit can still move a just-mapped window
var IGNORED_CLASSES = ["org.qt-project.qml", "krunner", "org.kde.krunner", "plasmashell",
    "org.kde.plasmashell", "spectacle", "org.kde.spectacle", "ksplashqml"];
var PIP_TITLES = ["picture-in-picture", "picture in picture"];

function lower(s) { return String(s === undefined || s === null ? "" : s).toLowerCase(); }

// Krohnkite floatConfig syntax: class[,class]:params or class[,class]:title:params.
function parseFloatRules(text) {
    var out = [];
    String(text || "").split("\n").forEach(function (line) {
        var s = line.trim();
        if (s === "" || s.charAt(0) === "#") return;
        var parts = s.split(":");
        if (parts.length > 3 || parts.length < 2) return;
        var classes = parts[0].split(",").map(function (c) { return c.trim(); })
            .filter(function (c) { return c !== ""; });
        out.push({ classes: classes, title: parts.length === 3 ? parts[1].trim() : "" });
    });
    return out;
}

function matchOne(pattern, value) {
    var p = lower(pattern).trim(), v = lower(value);
    if (p.length > 2 && p.charAt(0) === "[" && p.charAt(p.length - 1) === "]")
        return v.indexOf(p.substring(1, p.length - 1)) !== -1;
    return p === v;
}

function ruleMatches(rules, cls, name, caption) {
    for (var i = 0; i < rules.length; i++) {
        var r = rules[i];
        var classOk = r.classes.length === 0 || r.classes.some(function (c) {
            return matchOne(c, cls) || matchOne(c, name);
        });
        var titleOk = r.title === "" || matchOne(r.title, caption);
        if (classOk && titleOk) return true;
    }
    return false;
}

// {x,y,w,h} -> {x,y,width,height} inside the work area.
function clampRect(r, area) {
    var w = Math.min(Math.max(1, Math.round(r.w)), area.width);
    var h = Math.min(Math.max(1, Math.round(r.h)), area.height);
    var x = Math.min(Math.max(Math.round(r.x), area.x), area.x + area.width - w);
    var y = Math.min(Math.max(Math.round(r.y), area.y), area.y + area.height - h);
    return { x: x, y: y, width: w, height: h };
}

function appKey(w) {
    return lower(w.desktopFileName || w.resourceClass || "");
}

function parseJson(text, fallback) {
    try {
        var v = JSON.parse(text);
        return v === null || typeof v !== "object" ? fallback : v;
    } catch (e) {
        return fallback;
    }
}

function createController(env) {
    var entries = {};
    var tracked = {};          // internalId -> info
    var cfg = {};
    var quietUntil = 0;
    var pending = [];          // flips waiting for the next tick
    var flushQueued = false;

    function readCfg() {
        var g = env.readConfig("RememberGeometry", true);
        cfg.geometry = !(g === false || g === "false");
        var ruledList = parseJson(env.readConfig("RuledClasses", "[]"), []);
        cfg.ruled = Array.isArray(ruledList) ? ruledList.map(lower) : [];
        cfg.rules = parseFloatRules(env.readConfig("FloatRules", ""));
        var forget = parseJson(env.readConfig("Forget", "{}"), {});
        cfg.forget = Array.isArray(forget) ? {} : forget;
        cfg.forgetAll = Number(env.readConfig("ForgetAllBefore", 0)) || 0;
    }

    function save() { env.store(JSON.stringify(entries)); }

    function applyForgets() {
        var changed = false;
        Object.keys(entries).forEach(function (k) {
            var t = entries[k].t || 0;
            if (t < cfg.forgetAll || (cfg.forget[k] !== undefined && t < Number(cfg.forget[k]))) {
                delete entries[k];
                changed = true;
                env.log("FLOATMEM: forgot " + k);
            }
        });
        return changed;
    }

    function ruled(w) {
        var cls = lower(w.resourceClass), name = lower(w.resourceName), key = appKey(w);
        if (cfg.ruled.indexOf(cls) !== -1 || cfg.ruled.indexOf(name) !== -1 || cfg.ruled.indexOf(key) !== -1)
            return true;
        return ruleMatches(cfg.rules, cls, name, w.caption);
    }

    function isPip(w) {
        var c = lower(w.caption);
        return PIP_TITLES.some(function (p) { return c.indexOf(p) !== -1; });
    }

    // Windows whose tiling we may remember at all.
    function eligible(w) {
        if (!w || w.deleted || !w.normalWindow || w.dialog || w.transient || w.utility || w.splash
            || w.specialWindow || w.popupWindow || w.modal || !w.resizeable || !(w.pid > 0))
            return false;
        var cls = lower(w.resourceClass);
        if (cls === "" || IGNORED_CLASSES.indexOf(cls) !== -1 || isPip(w) || ruled(w)) return false;
        var area = env.area(w), max = w.maxSize;
        // Krohnkite may float a window that can't fill a tile by itself.
        if (max && (max.width < area.width / 2 || max.height < area.height / 2)) return false;
        return true;
    }

    // Flags that mean someone else (scratchpad, pin, PiP, fullscreen-fill) has it.
    function special(w) {
        return !!(w.skipPager || w.skipSwitcher || w.skipTaskbar || w.keepAbove || w.onAllDesktops
            || w.fullScreen || w.maximizeMode > 0);
    }

    function geomOf(w) {
        var g = w.frameGeometry;
        return { x: g.x, y: g.y, w: g.width, h: g.height };
    }

    function remember(info, w, g) {
        entries[info.key] = { cls: String(w.resourceClass), app: String(w.desktopFileName || ""),
            x: Math.round(g.x), y: Math.round(g.y), w: Math.round(g.w), h: Math.round(g.h), t: env.now() };
    }

    function forgetKey(key) {
        if (!entries[key]) return false;
        delete entries[key];
        return true;
    }

    function queueFlip(info, w) {
        pending.push({ id: info.id, t: env.now(), special: special(w) });
        if (!flushQueued) {
            flushQueued = true;
            env.later(processFlips, 0);
        }
    }

    function processFlips() {
        flushQueued = false;
        var batch = pending;
        pending = [];
        var ids = [];
        batch.forEach(function (f) { if (ids.indexOf(f.id) === -1) ids.push(f.id); });
        if (ids.length !== 1) return;   // several windows at once: not one Meta+T
        var info = tracked[ids[0]];
        if (!info || info.armed) return;
        var w = info.window;
        if (w.deleted) return;
        var suppressed = batch.some(function (f) {
            return f.special || f.t < quietUntil || f.t - info.openedAt < SETTLE_MS
                || f.t - info.lastSpecial < SPECIAL_MS;
        }) || special(w);
        if (suppressed) return;
        if (w.keepBelow) {
            if (info.intent === "tile") return;
            info.intent = "tile";
            if (forgetKey(info.key)) {
                env.log("FLOATMEM: " + info.key + " tiled by hand, forgotten");
                env.requestSave(true);
            }
        } else {
            info.intent = "float";
            info.geom = geomOf(w);
            remember(info, w, info.geom);
            env.log("FLOATMEM: " + info.key + " floated by hand at " + JSON.stringify(info.geom));
            env.requestSave(true);
        }
    }

    function place(info, target, attempt) {
        var w = info.window;
        if (w.deleted || info.userMoved || w.keepBelow || special(w) || !tracked[info.id]) return;
        var g = w.frameGeometry;
        if (g.x !== target.x || g.y !== target.y || g.width !== target.width || g.height !== target.height)
            w.frameGeometry = env.rect ? env.rect(target.x, target.y, target.width, target.height)
                : { x: target.x, y: target.y, width: target.width, height: target.height };
        info.geom = { x: target.x, y: target.y, w: target.width, h: target.height };
        if (attempt === 0) env.later(function () { place(info, target, 1); }, REASSERT_MS);
    }

    function placeRemembered(info) {
        var w = info.window, e = entries[info.key];
        info.placePending = false;
        if (e && cfg.geometry && !w.keepBelow && !special(w)) place(info, clampRect(e, env.area(w)), 0);
        else if (!w.keepBelow) info.geom = geomOf(w);
    }

    function afterOpen(info) {
        var w = info.window;
        if (w.deleted || !tracked[info.id]) return;
        if (info.armed) {
            // Krohnkite never committed (another desktop, or not managed): hand
            // the window back. keepBelow first, so our own handler stays quiet.
            info.armed = false;
            if (!(w.skipSwitcher || w.skipTaskbar)) {
                w.keepBelow = false;
                w.skipPager = false;
            }
            env.log("FLOATMEM: " + info.key + " was not floated by Krohnkite, left to it");
            return;
        }
        if (info.floatedByUs) {
            if (info.placePending) placeRemembered(info);   // Krohnkite's commit didn't move it
            else if (!w.keepBelow && !info.geom) info.geom = geomOf(w);
            return;
        }
        if (info.intent === null && w.keepBelow) info.intent = "tile";
    }

    function connectWindow(info) {
        var w = info.window;
        var c = info.conns;
        function on(sig, fn) { if (w[sig]) { w[sig].connect(fn); c.push([sig, fn]); } }
        on("keepBelowChanged", function () {
            if (info.armed) {
                if (w.keepBelow) return;
                // Krohnkite's float commit (layer first, before it binds skipPagerChanged).
                info.armed = false;
                if (w.skipSwitcher || w.skipTaskbar) {
                    env.log("FLOATMEM: " + info.key + " claimed by the scratchpad while opening");
                    return;
                }
                w.skipPager = false;
                info.lastSpecial = -Infinity;
                info.floatedByUs = true;
                info.intent = "float";
                info.placePending = true;   // Krohnkite assigns its float geometry next
                return;
            }
            queueFlip(info, w);
        });
        function markSpecial() { if (!info.armed) info.lastSpecial = env.now(); }
        ["keepAboveChanged", "skipPagerChanged", "skipSwitcherChanged", "desktopsChanged",
            "fullScreenChanged", "maximizedChanged"].forEach(function (s) { on(s, markSpecial); });
        on("frameGeometryChanged", function () {
            // Krohnkite's float commit just moved it: place it now, still inside
            // windowAdded, so no frame is painted at the old spot.
            if (info.placePending) { placeRemembered(info); return; }
            if (info.armed || w.keepBelow || special(w) || info.intent !== "float") return;
            if (env.now() - info.lastSpecial < SPECIAL_MS) return;
            info.geom = geomOf(w);
            if (w.move || w.resize) info.userMoved = true;
            if (env.now() - info.openedAt < SETTLE_MS || !entries[info.key]) return;
            remember(info, w, info.geom);
            env.requestSave(false);
        });
    }

    function track(w, opening) {
        var info = { id: String(w.internalId), window: w, key: appKey(w), intent: null, armed: false,
            floatedByUs: false, placePending: false, geom: null, openedAt: opening ? env.now() : -Infinity,
            lastSpecial: -Infinity, userMoved: false, conns: [] };
        tracked[info.id] = info;
        connectWindow(info);
        return info;
    }

    function untrack(info) {
        info.conns.forEach(function (p) { try { info.window[p[0]].disconnect(p[1]); } catch (e) {} });
        info.conns = [];
        delete tracked[info.id];
    }

    return {
        start: function (existing) {
            readCfg();
            entries = parseJson(env.load(), {});
            if (Array.isArray(entries)) entries = {};
            if (applyForgets()) save();
            (existing || []).forEach(function (w) {
                if (!eligible(w)) return;
                var info = track(w, false);
                info.intent = w.keepBelow ? "tile" : null;
            });
            env.log("FLOATMEM: loaded, " + Object.keys(entries).length + " remembered apps");
        },
        windowAdded: function (w) {
            if (!eligible(w)) return;
            var info = track(w, true);
            var e = entries[info.key];
            if (e) {
                if (w.keepBelow) {
                    env.log("FLOATMEM: handler order is wrong (Krohnkite saw " + info.key
                        + " first, so it stays tiled); run ashlar-login-order");
                } else if (!special(w) && env.onCurrentDesktop(w) && !env.padShown()) {
                    info.armed = true;
                    w.keepBelow = true;    // the marker Krohnkite's float commit clears
                    w.skipPager = true;    // floatSkipPagerWindows: Krohnkite floats it
                    env.log("FLOATMEM: " + info.key + " opens floating");
                }
            }
            env.later(function () { afterOpen(info); }, 0);
        },
        windowRemoved: function (w) {
            var info = tracked[String(w.internalId)];
            if (!info) return;
            untrack(info);
            for (var id in tracked) if (tracked[id].key === info.key) return;  // not the app's last
            if (info.intent === "float" && info.geom) {
                remember(info, w, info.geom);
                env.log("FLOATMEM: " + info.key + " closed floating, remembered");
                env.requestSave(true);
            } else if (info.intent === "tile" && forgetKey(info.key)) {
                env.log("FLOATMEM: " + info.key + " closed tiled, forgotten");
                env.requestSave(true);
            }
        },
        configChanged: function () {
            quietUntil = env.now() + QUIET_MS;
            readCfg();
            if (applyForgets()) save();
        },
        stop: function () { Object.keys(tracked).forEach(function (id) { untrack(tracked[id]); }); },
        save: save,
        entries: function () { return entries; },
        trackedCount: function () { return Object.keys(tracked).length; }
    };
}
