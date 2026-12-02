.pragma library
// Keyboard/mouse logic of the theme picker grid (ThemePicker.qml), kept free of
// QML so node can test it (tools/themepicker/test-nav.cjs).
//
// state: { index }
// themes: [{ id, name, ... }] in display order; cols: cards per row.
// Every call returns { state, effect }; effect is null, { type: "close" } or
// { type: "apply", id }. Nothing outside this file decides to apply a theme.
//
// Keys are normalised names: up down left right tab backtab home end enter
// escape nexttab prevtab, or a single character (digit or letter, any case).
// key()/choose() work on one list; the tab functions at the bottom wrap them.

function initial(themes, current) {
    const i = themes.findIndex(t => t.id === current);
    return { index: i < 0 ? 0 : i };
}

function result(state, effect) {
    return { state: state, effect: effect || null };
}

// Cards per row for n themes: one row up to 4, then balanced rows of 3 or 4.
function columns(n) {
    if (n <= 4) return Math.max(1, n);
    if (n <= 6) return 3;
    return 4;
}

function at(i) { return { index: i }; }

function step(state, n, delta) {          // Tab / h / l: through the list, wrapping
    if (n === 0) return result(state);
    return result(at(((state.index + delta) % n + n) % n));
}

function vertical(state, n, cols, dir) {  // j / k: same column one row down / up
    if (n === 0) return result(state);
    const row = Math.floor(state.index / cols), lastRow = Math.floor((n - 1) / cols);
    if (dir > 0) {
        if (row >= lastRow) return result(state);
        return result(at(Math.min(state.index + cols, n - 1)));   // short last row: its last card
    }
    if (row === 0) return result(state);
    return result(at(state.index - cols));
}

function pick(state, i, themes) {
    const t = themes[i];
    if (!t) return result(state);
    return result(at(i), { type: "apply", id: t.id });
}

function key(state, k, themes, cols) {
    const n = themes.length;
    const name = String(k).length === 1 ? String(k).toLowerCase() : String(k);
    switch (name) {
    case "escape": return result(state, { type: "close" });
    case "enter": return pick(state, state.index, themes);
    case "right": case "l": return step(state, n, 1);
    case "left": case "h": return step(state, n, -1);
    case "tab": return step(state, n, 1);
    case "backtab": return step(state, n, -1);
    case "down": case "j": return vertical(state, n, cols, 1);
    case "up": case "k": return vertical(state, n, cols, -1);
    case "home": return n ? result(at(0)) : result(state);
    case "end": return n ? result(at(n - 1)) : result(state);
    }
    if (/^[1-9]$/.test(name)) {
        const i = Number(name) - 1;
        return i < n ? pick(state, i, themes) : result(state);
    }
    return result(state);
}

// Mouse click on card i.
function choose(state, i, themes) {
    return pick(state, i, themes);
}

// Index of the theme a test hook asks for, -1 if it isn't offered.
function indexOf(themes, id) {
    return themes.findIndex(t => t.id === id);
}

// ------------------------------------------------------------------ tabs
// Tabs (Theme Manager Phase 2): a fixed "All" tab first, then one per folder whose
// picker toggle is on and that holds at least one offered theme (library folder
// order), then "Unsorted" (offered themes in no folder) when it's non-empty AND
// differs from All (if no offered theme is in a folder, it would just repeat All).
// themes = the offered list in picker order (favourites first, library order);
// folders = [{ id, name, picker }]. A tab is { id, name, themes }; ids are
// "all", "unsorted" or "f:<folder id>" (prefixed so a folder can't be called "all").
//
// Tab-aware state: { tab, index }, index within tabs[tab].themes.

function tabs(themes, folders) {
    themes = themes || [];
    const out = [{ id: "all", name: "All", themes: themes.slice() }];
    for (const f of folders || []) {
        if (!f || f.picker === false) continue;
        const ts = themes.filter(t => (t.folders || []).indexOf(f.id) >= 0);
        if (ts.length) out.push({ id: "f:" + f.id, name: String(f.name || f.id), themes: ts });
    }
    const unsorted = themes.filter(t => !(t.folders || []).length);
    if (unsorted.length && unsorted.length < themes.length)
        out.push({ id: "unsorted", name: "Unsorted", themes: unsorted });
    return out;
}

function tabIndex(tabList, id) {
    return tabList.findIndex(t => t.id === id);
}

// Where the picker opens: the tab used last (All if it no longer exists), the
// current theme preselected if that tab has it, else the first card.
function openState(tabList, lastTab, current) {
    const ti = Math.max(0, tabIndex(tabList, lastTab));
    return onTab(ti, tabList, current);
}

function onTab(ti, tabList, current) {
    const ts = (tabList[ti] || { themes: [] }).themes;
    const i = ts.findIndex(t => t.id === current);
    return { tab: ti, index: i < 0 ? 0 : i };
}

// Next / previous tab (wrapping); selection = current theme if there, else first.
function switchTab(state, tabList, delta, current) {
    const n = tabList.length;
    if (n <= 1) return result(state);
    return result(onTab(((state.tab + delta) % n + n) % n, tabList, current));
}

// Click on tab ti.
function selectTab(state, tabList, ti, current) {
    if (ti < 0 || ti >= tabList.length || ti === state.tab) return result(state);
    return result(onTab(ti, tabList, current));
}

// Keys with tabs: nexttab/prevtab (Ctrl+Tab / Ctrl+Shift+Tab) and e/q switch
// tabs; everything else is key() inside the current tab's themes.
function tabKey(state, k, tabList, cols, current) {
    const name = String(k).length === 1 ? String(k).toLowerCase() : String(k);
    if (name === "nexttab" || name === "e") return switchTab(state, tabList, 1, current);
    if (name === "prevtab" || name === "q") return switchTab(state, tabList, -1, current);
    const ts = (tabList[state.tab] || { themes: [] }).themes;
    const r = key({ index: state.index }, k, ts, cols);
    return result({ tab: state.tab, index: r.state.index }, r.effect);
}

// Click on card i of the current tab.
function tabChoose(state, i, tabList) {
    const r = choose({ index: state.index }, i, (tabList[state.tab] || { themes: [] }).themes);
    return result({ tab: state.tab, index: r.state.index }, r.effect);
}

// ------------------------------------------------------------------ styles
// kwinrc [Script-ashlar-theme-picker] Style -> the QML component themepicker.qml loads.
// Absent or unknown = the grid (the helper already normalises; this is the second guard).
const STYLE_FILES = { grid: "ThemePicker.qml", list: "StyleList.qml", carousel: "StyleCarousel.qml", blades: "StyleBlades.qml" };

function styleFile(style) {
    const s = String(style || "").toLowerCase();
    return Object.prototype.hasOwnProperty.call(STYLE_FILES, s) ? STYLE_FILES[s] : STYLE_FILES.grid;
}

// The style's dim (black, this alpha). themepicker.qml makes it the window colour, so the
// KWin effect fades it with the window and the style's card layer can move without moving the dim.
const BACKDROP_ALPHA = { "ThemePicker.qml": 0.55, "StyleList.qml": 0.55, "StyleCarousel.qml": 0.8, "StyleBlades.qml": 0.8 };

function backdropAlpha(file) {
    return Object.prototype.hasOwnProperty.call(BACKDROP_ALPHA, file) ? BACKDROP_ALPHA[file] : 0.55;
}

// Test hook: pick id. Stays on the current tab if it has it, else goes to All.
function testPick(state, tabList, id) {
    let ti = state.tab, i = indexOf((tabList[ti] || { themes: [] }).themes, id);
    if (i < 0) { ti = 0; i = indexOf((tabList[0] || { themes: [] }).themes, id); }
    if (i < 0) return result(state);
    return result({ tab: ti, index: i }, { type: "apply", id: tabList[ti].themes[i].id });
}
