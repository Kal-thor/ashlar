.pragma library
// Keyboard/mouse logic of the power menu (powermenu.qml), kept free of QML so
// it can be tested in node (tools/power/test-nav.cjs).
//
// state: { index, phase: "menu" | "confirm" | "countdown", pending, remaining }
// entries: [{ id, key (lower-case mnemonic letter), destructive }]
// opts: { confirm: "countdown" | "confirm", seconds }
// Every call returns { state, effect }; effect is null, { type: "close" } or
// { type: "run", id }. Nothing outside this file decides to run an action.
//
// Keys are normalised names: up down left right tab backtab enter escape, or
// a single character (digit or letter, any case).

function initial(entries) {
    return { index: 0, phase: "menu", pending: -1, remaining: 0 };
}

function result(state, effect) {
    return { state: state, effect: effect || null };
}

function moved(state, entries, step) {
    const n = entries.length;
    if (n === 0) return result(state);
    return result({ index: ((state.index + step) % n + n) % n, phase: "menu", pending: -1, remaining: 0 });
}

function backToMenu(state, index) {
    return { index: index === undefined ? state.index : index, phase: "menu", pending: -1, remaining: 0 };
}

// Pick entry i: Cancel closes, harmless entries run at once, destructive ones
// first ask (confirm) or count down.
function pick(state, i, entries, opts) {
    const e = entries[i];
    if (!e) return result(state);
    if (e.id === "cancel") return result(state, { type: "close" });
    if (!e.destructive) return result(state, { type: "run", id: e.id });
    const seconds = Math.floor(Number(opts && opts.seconds) || 0);
    if (opts && opts.confirm === "countdown" && seconds > 0)
        return result({ index: i, phase: "countdown", pending: i, remaining: seconds });
    return result({ index: i, phase: "confirm", pending: i, remaining: 0 });
}

function entryForChar(ch, entries) {
    if (/^[1-9]$/.test(ch)) {
        const i = Number(ch) - 1;
        return i < entries.length ? i : -2;   // -2: a digit with no entry: ignore
    }
    return entries.findIndex(e => e.key === ch);
}

const NEXT = ["down", "right", "tab", "j"];
const PREV = ["up", "left", "backtab", "k"];

function key(state, k, entries, opts) {
    const name = String(k).length === 1 ? String(k).toLowerCase() : String(k);
    if (state.phase !== "menu") {
        // Waiting for confirmation: Enter or the same key again does it; any
        // other key only cancels (it never runs a different action).
        const p = entries[state.pending];
        if (name === "enter" || (p && (name === p.key || entryForChar(name, entries) === state.pending)))
            return result(backToMenu(state), { type: "run", id: p.id });
        return result(backToMenu(state, state.pending));
    }
    if (name === "escape") return result(state, { type: "close" });
    if (name === "enter") return pick(state, state.index, entries, opts);
    if (name.length === 1) {
        const i = entryForChar(name, entries);
        if (i >= 0) return pick(state, i, entries, opts);
        if (i === -2) return result(state);
        if (name === "l") return moved(state, entries, 1);    // h/l move unless an entry uses them
        if (name === "h") return moved(state, entries, -1);
    }
    if (NEXT.indexOf(name) >= 0) return moved(state, entries, 1);
    if (PREV.indexOf(name) >= 0) return moved(state, entries, -1);
    return result(state);
}

// Mouse click on entry i.
function choose(state, i, entries, opts) {
    if (state.phase !== "menu") {
        if (i === state.pending) return result(backToMenu(state), { type: "run", id: entries[i].id });
        return result(backToMenu(state, i));
    }
    return pick({ index: i, phase: "menu", pending: -1, remaining: 0 }, i, entries, opts);
}

// One second of the countdown passed.
function tick(state, entries) {
    if (state.phase !== "countdown") return result(state);
    const left = state.remaining - 1;
    if (left <= 0) return result(backToMenu(state), { type: "run", id: entries[state.pending].id });
    return result({ index: state.index, phase: "countdown", pending: state.pending, remaining: left });
}

// "1 L": the number key and the letter for entry i.
function hint(entries, i) {
    const e = entries[i];
    const parts = [];
    if (i < 9) parts.push(String(i + 1));
    if (e && e.key) parts.push(e.key.toUpperCase());
    return parts.join(" ");
}
