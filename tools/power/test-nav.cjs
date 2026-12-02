// Offline tests for the power menu's keyboard logic (tools/power/nav.js).
// Run: node tools/power/test-nav.cjs
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "nav.js"), "utf8").replace(/^\.pragma library.*$/m, "");
const nav = {};
vm.runInNewContext(src + "\nthis.exports = { initial, key, choose, tick, hint };", nav);
const N = nav.exports;

let failures = 0, passes = 0;
function check(name, cond, detail) {
    if (cond) { passes++; console.log("PASS " + name); }
    else { failures++; console.log("FAIL " + name + (detail ? " — " + detail : "")); }
}
const ENTRIES = [
    { id: "lock", key: "l", destructive: false },
    { id: "suspend", key: "s", destructive: false },
    { id: "logout", key: "o", destructive: true },
    { id: "reboot", key: "r", destructive: true },
    { id: "firmware", key: "f", destructive: true },
    { id: "shutdown", key: "p", destructive: true },
    { id: "cancel", key: "c", destructive: false },
];
const COUNTDOWN = { confirm: "countdown", seconds: 3 };
const CONFIRM = { confirm: "confirm", seconds: 3 };
function press(state, keys, opts, entries) {
    let effect = null;
    for (const k of keys) {
        const r = N.key(state, k, entries || ENTRIES, opts || COUNTDOWN);
        state = r.state; effect = r.effect;
    }
    return { state, effect };
}

// --- moving ---
let s = N.initial(ENTRIES);
check("starts on the first entry in the menu", s.index === 0 && s.phase === "menu");
check("down / j / tab / right move to the next entry",
    ["down", "j", "tab", "right"].every(k => press(N.initial(ENTRIES), [k]).state.index === 1));
check("up / k / backtab / left move to the previous entry, wrapping",
    ["up", "k", "backtab", "left"].every(k => press(N.initial(ENTRIES), [k]).state.index === ENTRIES.length - 1));
check("moving past the last entry wraps to the first", press(N.initial(ENTRIES), Array(ENTRIES.length).fill("down")).state.index === 0);
check("h and l move when no entry uses them",
    press(N.initial(ENTRIES.filter(e => e.key !== "l")), ["l"], COUNTDOWN, ENTRIES.filter(e => e.key !== "l")).state.index === 1
    && press(N.initial(ENTRIES), ["h"]).state.index === ENTRIES.length - 1);
check("moving has no effect", press(N.initial(ENTRIES), ["down"]).effect === null);

// --- choosing ---
let r = press(N.initial(ENTRIES), ["enter"]);
check("enter on lock runs it at once (not destructive)", r.effect && r.effect.type === "run" && r.effect.id === "lock");
r = press(N.initial(ENTRIES), ["l"]);
check("mnemonic l runs lock even though l is a direction key", r.effect && r.effect.id === "lock");
r = press(N.initial(ENTRIES), ["2"]);
check("number key 2 runs the second entry (suspend)", r.effect && r.effect.id === "suspend");
r = press(N.initial(ENTRIES), ["9"]);
check("a number past the end does nothing", r.effect === null && r.state.phase === "menu");
r = press(N.initial(ENTRIES), ["S"]);
check("mnemonics ignore case", r.effect && r.effect.id === "suspend");
r = press(N.initial(ENTRIES), ["x"]);
check("an unused letter does nothing", r.effect === null && r.state.index === 0 && r.state.phase === "menu");
r = press(N.initial(ENTRIES), ["c"]);
check("cancel entry closes", r.effect && r.effect.type === "close");
r = press(N.initial(ENTRIES), ["escape"]);
check("escape in the menu closes", r.effect && r.effect.type === "close");

// --- countdown (default) ---
r = press(N.initial(ENTRIES), ["r"]);
check("destructive entry starts a countdown, nothing runs yet",
    r.effect === null && r.state.phase === "countdown" && r.state.remaining === 3 && ENTRIES[r.state.pending].id === "reboot");
check("countdown selects the pending entry", r.state.index === r.state.pending);
let t = N.tick(r.state, ENTRIES);
check("a tick counts down without running", t.effect === null && t.state.remaining === 2);
t = N.tick(t.state, ENTRIES); t = N.tick(t.state, ENTRIES);
check("countdown reaching zero runs the action", t.effect && t.effect.type === "run" && t.effect.id === "reboot");
r = press(N.initial(ENTRIES), ["r", "escape"]);
check("escape during the countdown cancels back to the menu (does not close)",
    r.effect === null && r.state.phase === "menu" && r.state.pending === -1);
t = N.tick(r.state, ENTRIES);
check("a tick after cancelling does nothing", t.effect === null && t.state.phase === "menu");
r = press(N.initial(ENTRIES), ["r", "enter"]);
check("enter during the countdown runs it now", r.effect && r.effect.id === "reboot");
r = press(N.initial(ENTRIES), ["r", "r"]);
check("the same mnemonic again runs it now", r.effect && r.effect.id === "reboot");
r = press(N.initial(ENTRIES), ["r", "down"]);
check("any other key cancels the countdown", r.effect === null && r.state.phase === "menu");
r = press(N.initial(ENTRIES), ["r", "p"]);
check("another mnemonic during a countdown only cancels (never runs the other)", r.effect === null && r.state.phase === "menu");

// --- confirm style ---
r = press(N.initial(ENTRIES), ["p"], CONFIRM);
check("confirm style asks first", r.effect === null && r.state.phase === "confirm" && ENTRIES[r.state.pending].id === "shutdown");
t = N.tick(r.state, ENTRIES);
check("confirm style never runs by itself", t.effect === null && t.state.phase === "confirm");
r = press(N.initial(ENTRIES), ["p", "enter"], CONFIRM);
check("enter confirms", r.effect && r.effect.id === "shutdown");
r = press(N.initial(ENTRIES), ["p", "escape"], CONFIRM);
check("escape backs out of the confirm step", r.effect === null && r.state.phase === "menu");
r = press(N.initial(ENTRIES), ["p", "escape", "escape"], CONFIRM);
check("a second escape then closes", r.effect && r.effect.type === "close");

// --- mouse ---
r = N.choose(N.initial(ENTRIES), 3, ENTRIES, COUNTDOWN);
check("clicking a destructive entry starts its countdown", r.effect === null && r.state.phase === "countdown" && r.state.pending === 3);
r = N.choose(r.state, 3, ENTRIES, COUNTDOWN);
check("clicking it again runs it now", r.effect && r.effect.id === "reboot");
r = N.choose(N.choose(N.initial(ENTRIES), 3, ENTRIES, COUNTDOWN).state, 1, ENTRIES, COUNTDOWN);
check("clicking another entry while counting down only cancels", r.effect === null && r.state.phase === "menu" && r.state.index === 1);
r = N.choose(N.initial(ENTRIES), 0, ENTRIES, COUNTDOWN);
check("clicking lock runs it", r.effect && r.effect.id === "lock");

// --- hints ---
check("hint shows number and letter", N.hint(ENTRIES, 0) === "1 L" && N.hint(ENTRIES, 5) === "6 P");

// --- empty / odd input ---
r = press(N.initial([]), ["enter", "down"], COUNTDOWN, []);
check("an empty menu never runs anything", r.effect === null);
r = press(N.initial(ENTRIES), ["r"], { confirm: "countdown", seconds: 0 });
check("a zero-second countdown falls back to a confirm step", r.effect === null && r.state.phase === "confirm");

console.log(`${passes} passed, ${failures} failed`);
process.exit(failures ? 1 : 0);
