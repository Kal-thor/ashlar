// node kwin/theme-picker/test.cjs — the KWin side of the theme picker and the
// wallpaper cycle keys/timer, with a fake KWin.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let failures = 0;
function check(name, cond) { console.log((cond ? "PASS " : "FAIL ") + name); if (!cond) failures++; }

function boot(config) {
    const added = [];
    const timers = [];
    function QTimer() {
        const t = { interval: 0, singleShot: false, running: false, starts: 0, handlers: [] };
        t.timeout = { connect: f => t.handlers.push(f) };
        t.start = () => { t.running = true; t.starts++; };
        t.stop = () => { t.running = false; };
        t.fire = () => t.handlers.forEach(f => f());
        timers.push(t);
        return t;
    }
    const ctx = {
        shortcuts: {}, calls: [], timers, QTimer, Math, Number, Array,
        workspace: { activeWindow: null, windowAdded: { connect: f => added.push(f) } },
        registerShortcut(id, title, key, fn) { ctx.shortcuts[id] = { title, key, fn }; },
        callDBus(...args) { ctx.calls.push(args); },
        readConfig(key, def) { return config && key in config ? config[key] : def; },
        print() {},
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "contents/code/main.js"), "utf8"), ctx);
    ctx.add = w => added.forEach(f => f(w));
    return ctx;
}
const H = ["io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper"];
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const k = boot();
check("registers ThemePicker on Meta+Ctrl+Shift+Space",
    k.shortcuts.ThemePicker && k.shortcuts.ThemePicker.key === "Meta+Ctrl+Shift+Space");
check("its title names it for the shortcut editor", /theme picker/i.test(k.shortcuts.ThemePicker.title));
check("registers the picker, next/previous wallpaper and the keyless timer sync only",
    same(Object.keys(k.shortcuts).sort(), ["ThemePicker", "WallpaperNext", "WallpaperPrevious", "WallpaperTimerSync"]));
k.shortcuts.ThemePicker.fn();
check("the key toggles the picker through the helper", same(k.calls, [[...H, "ToggleThemePicker"]]));
const picker = { caption: "Theme picker", keepAbove: false };
k.add(picker);
check("the picker window is kept above and focused", picker.keepAbove === true && k.workspace.activeWindow === picker);
const other = { caption: "Theme picker notes - Kate", keepAbove: false };
k.add(other);
check("other windows are left alone", other.keepAbove === false && k.workspace.activeWindow === picker);
const meta = JSON.parse(fs.readFileSync(path.join(__dirname, "metadata.json"), "utf8"));
check("plugin id theme-picker (no KWin effect/script uses it)", meta.KPlugin.Id === "ashlar-theme-picker");

// ---- wallpaper keys
check("next wallpaper on Meta+Ctrl+Shift+W", k.shortcuts.WallpaperNext.key === "Meta+Ctrl+Shift+W");
check("previous wallpaper on Meta+Ctrl+Alt+Shift+W", k.shortcuts.WallpaperPrevious.key === "Meta+Ctrl+Alt+Shift+W");
check("the timer sync action has no key", k.shortcuts.WallpaperTimerSync.key === "");
check("wallpaper titles say what they do",
    /next wallpaper/i.test(k.shortcuts.WallpaperNext.title) && /previous wallpaper/i.test(k.shortcuts.WallpaperPrevious.title));
k.calls.length = 0;
k.shortcuts.WallpaperNext.fn();
k.shortcuts.WallpaperPrevious.fn();
check("keys call the helper with +1 / -1, not from the timer",
    same(k.calls, [[...H, "CycleWallpaper", 1, false], [...H, "CycleWallpaper", -1, false]]));

// ---- timer
const t = k.timers[0];
check("one QTimer, off by default (no config)", k.timers.length === 1 && !t.running);
const t15 = boot({ WallpaperTimerMinutes: 15 });
check("a configured timer starts at load with the interval in ms",
    t15.timers[0].running && t15.timers[0].interval === 15 * 60000 && !t15.timers[0].singleShot);
t15.timers[0].fire();
check("a tick asks the helper for the next wallpaper, flagged as the timer's",
    same(t15.calls, [[...H, "CycleWallpaper", 1, true]]));
const startsBefore = t15.timers[0].starts;
t15.shortcuts.WallpaperNext.fn();
check("a key press restarts the countdown", t15.timers[0].starts === startsBefore + 1);
t15.calls.length = 0;
t15.shortcuts.WallpaperTimerSync.fn();
const call = t15.calls[0];
check("timer sync re-reads the minutes through the helper",
    call && same(call.slice(0, 4), [...H, "WallpaperTimer"]) && typeof call[4] === "function");
call[4](5);
check("the helper's answer sets the new interval", t15.timers[0].running && t15.timers[0].interval === 5 * 60000);
call[4](0);
check("0 turns it off", !t15.timers[0].running);
call[4](-3);
check("nonsense turns it off", !t15.timers[0].running);
call[4](30);
call[4](24 * 60 + 1);
check("more than a day turns it off", !t15.timers[0].running);
const tBad = boot({ WallpaperTimerMinutes: "abc" });
check("a bad config value means off", !tBad.timers[0].running);
k.calls.length = 0;
k.shortcuts.WallpaperNext.fn();
check("with the timer off, keys don't start it", !k.timers[0].running);
process.exit(failures ? 1 : 0);
