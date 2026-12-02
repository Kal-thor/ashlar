// Offline tests for the theme picker's grid logic (tools/themepicker/nav.js).
// Run: node tools/themepicker/test-nav.cjs
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "nav.js"), "utf8").replace(/^\.pragma library.*$/m, "");
const nav = {};
vm.runInNewContext(src + "\nthis.exports = { initial, key, choose, columns, indexOf, tabs, tabIndex, openState, switchTab, selectTab, tabKey, tabChoose, testPick, styleFile };", nav);
const N = nav.exports;

let failures = 0, passes = 0;
function check(name, cond, detail) {
    if (cond) { passes++; console.log("PASS " + name); }
    else { failures++; console.log("FAIL " + name + (detail ? " — " + detail : "")); }
}
const T = n => Array.from({ length: n }, (_, i) => ({ id: "t" + i, name: "Theme " + i }));
const FIVE = T(5), SEVEN = T(7);
function press(state, keys, themes, cols) {
    let effect = null;
    for (const k of keys) {
        const r = N.key(state, k, themes, cols);
        state = r.state; effect = r.effect;
    }
    return { state, effect };
}

// --- start ---
check("starts on the current theme", N.initial(FIVE, "t3").index === 3);
check("starts on the first card when the current theme isn't offered", N.initial(FIVE, "other").index === 0);
check("an empty picker starts at 0", N.initial([], "x").index === 0);

// --- layout ---
check("columns: one row up to four", [1, 2, 3, 4].every(n => N.columns(n) === n));
check("columns: 5-6 themes in rows of 3, more in rows of 4", N.columns(5) === 3 && N.columns(6) === 3 && N.columns(9) === 4);
check("columns never 0", N.columns(0) === 1);

// --- moving (5 themes, 3 per row: 0 1 2 / 3 4) ---
let s = { index: 0 };
check("l / right / tab move to the next card", ["l", "right", "tab"].every(k => press(s, [k], FIVE, 3).state.index === 1));
check("h / left / backtab wrap from the first to the last", ["h", "left", "backtab"].every(k => press(s, [k], FIVE, 3).state.index === 4));
check("l wraps from the last card to the first", press({ index: 4 }, ["l"], FIVE, 3).state.index === 0);
check("j / down go one row down in the same column", ["j", "down"].every(k => press({ index: 1 }, [k], FIVE, 3).state.index === 4));
check("j into a short last row lands on its last card", press({ index: 2 }, ["j"], FIVE, 3).state.index === 4);
check("j on the last row stays", press({ index: 3 }, ["j"], FIVE, 3).state.index === 3);
check("k / up go one row up", ["k", "up"].every(k => press({ index: 4 }, [k], FIVE, 3).state.index === 1));
check("k on the first row stays", press({ index: 2 }, ["k"], FIVE, 3).state.index === 2);
check("home / end", press({ index: 2 }, ["home"], FIVE, 3).state.index === 0 && press({ index: 0 }, ["end"], FIVE, 3).state.index === 4);
check("upper-case letters move too", press({ index: 0 }, ["L"], FIVE, 3).state.index === 1);
check("moving has no effect", press(s, ["j", "l", "k", "h", "tab"], SEVEN, 4).effect === null);
check("4 columns: j from 2 goes to 6", press({ index: 2 }, ["j"], SEVEN, 4).state.index === 6);
check("4 columns: j from 3 (no card below) goes to the last card", press({ index: 3 }, ["j"], SEVEN, 4).state.index === 6);

// --- choosing ---
let r = press({ index: 2 }, ["enter"], FIVE, 3);
check("enter applies the selected theme", r.effect && r.effect.type === "apply" && r.effect.id === "t2");
r = press({ index: 0 }, ["3"], FIVE, 3);
check("number key 3 applies the third theme", r.effect && r.effect.id === "t2" && r.state.index === 2);
r = press({ index: 0 }, ["9"], FIVE, 3);
check("a number past the end does nothing", r.effect === null && r.state.index === 0);
r = press({ index: 0 }, ["x"], FIVE, 3);
check("an unused letter does nothing", r.effect === null && r.state.index === 0);
r = press({ index: 1 }, ["escape"], FIVE, 3);
check("escape closes without applying", r.effect && r.effect.type === "close");
r = N.choose({ index: 0 }, 4, FIVE);
check("clicking a card applies it", r.effect && r.effect.id === "t4" && r.state.index === 4);
r = N.choose({ index: 0 }, 9, FIVE);
check("clicking outside the list does nothing", r.effect === null);
r = press({ index: 0 }, ["enter", "down", "l"], [], 1);
check("an empty picker never applies anything", r.effect === null);

// --- test hook lookup ---
check("indexOf finds an offered theme", N.indexOf(FIVE, "t3") === 3);
check("indexOf refuses one that isn't offered", N.indexOf(FIVE, "nope") === -1);

// --- tabs (Theme Manager Phase 2) ---
const LIB = [
    { id: "fav", folders: ["mine"] },          // favourite first: order is the offered list's
    { id: "a1", folders: ["aether"] },
    { id: "m1", folders: ["mine"] },
    { id: "both", folders: ["mine", "kde"] },  // tags: shows in every one of its on-folders
    { id: "loose", folders: [] },              // unsorted
    { id: "m2", folders: ["mine", "off"] },
];
const FOLDERS = [
    { id: "mine", name: "My themes", picker: true },
    { id: "empty", name: "Empty", picker: true },
    { id: "aether", name: "Aether", picker: true },
    { id: "off", name: "Switched off", picker: false },
    { id: "kde", name: "KDE / third-party", picker: true },
];
const TABS = N.tabs(LIB, FOLDERS);
const ids = tl => tl.map(t => t.id).join(",");
check("tabs: All first, folders in library order, Unsorted last",
      ids(TABS) === "all,f:mine,f:aether,f:kde,unsorted", ids(TABS));
check("tabs: All holds every offered theme in order", TABS[0].name === "All" && ids(TABS[0].themes) === "fav,a1,m1,both,loose,m2");
check("tabs: a folder tab keeps the offered order", ids(TABS[1].themes) === "fav,m1,both,m2" && TABS[1].name === "My themes");
check("tabs: a theme in two on-folders shows in both", ids(TABS[3].themes) === "both");
check("tabs: no tab for an empty folder or a folder switched off",
      N.tabIndex(TABS, "f:empty") < 0 && N.tabIndex(TABS, "f:off") < 0);
check("tabs: Unsorted = offered themes in no folder", ids(TABS[4].themes) === "loose");
check("tabs: no Unsorted tab when nothing is unsorted",
      ids(N.tabs(LIB.filter(t => t.id !== "loose"), FOLDERS)) === "all,f:mine,f:aether,f:kde");
check("tabs: no Unsorted tab when it would repeat All",
      ids(N.tabs([{ id: "x", folders: [] }, { id: "y" }], FOLDERS)) === "all");
check("tabs: folders with picker missing count as on", ids(N.tabs([{ id: "x", folders: ["n"] }], [{ id: "n", name: "N" }])) === "all,f:n");
check("tabs: no themes still gives an (empty) All tab", ids(N.tabs([], FOLDERS)) === "all" && N.tabs([], FOLDERS)[0].themes.length === 0);
check("tabs: a folder called 'all' can't clash with All", ids(N.tabs([{ id: "x", folders: ["all"] }, { id: "y", folders: [] }], [{ id: "all", name: "all" }])) === "all,f:all,unsorted");

let o = N.openState(TABS, "f:aether", "a1");
check("opens on the tab used last", o.tab === 2 && o.index === 0);
o = N.openState(TABS, "f:gone", "m1");
check("a tab that no longer exists falls back to All, current preselected", o.tab === 0 && o.index === 2);
o = N.openState(TABS, "f:mine", "both");
check("current theme preselected on the last tab", o.tab === 1 && o.index === 2);
o = N.openState(TABS, "f:mine", "a1");
check("current theme not on that tab: first card", o.tab === 1 && o.index === 0);
check("no saved tab: All", N.openState(TABS, "", "x").tab === 0);

function tpress(state, keys, current) {
    let effect = null;
    for (const k of keys) { const r = N.tabKey(state, k, TABS, 4, current); state = r.state; effect = r.effect; }
    return { state, effect };
}
let t = tpress({ tab: 0, index: 2 }, ["nexttab"], "both");
check("Ctrl+Tab: next tab, current theme preselected there", t.state.tab === 1 && t.state.index === 2 && t.effect === null);
check("e is next tab too, Q/E any case", tpress({ tab: 0, index: 0 }, ["E"], "").state.tab === 1 && tpress({ tab: 1, index: 0 }, ["q"], "").state.tab === 0);
check("prevtab wraps from All to the last tab", tpress({ tab: 0, index: 0 }, ["prevtab"], "").state.tab === 4);
check("nexttab wraps from the last tab to All", tpress({ tab: 4, index: 0 }, ["nexttab"], "").state.tab === 0);
check("switching tabs never applies", tpress({ tab: 0, index: 0 }, ["e", "e", "q", "nexttab", "prevtab"], "").effect === null);
check("one tab: switching does nothing", N.tabKey({ tab: 0, index: 1 }, "e", [TABS[0]], 4, "").state.index === 1);
t = tpress({ tab: 1, index: 0 }, ["l", "l"], "");
check("grid keys move inside the current tab", t.state.tab === 1 && t.state.index === 2);
t = tpress({ tab: 1, index: 3 }, ["l"], "");
check("wrapping stays inside the tab", t.state.index === 0);
t = tpress({ tab: 1, index: 0 }, ["2"], "");
check("1-9 index the current tab", t.effect && t.effect.id === "m1" && t.state.tab === 1);
t = tpress({ tab: 2, index: 0 }, ["2"], "");
check("a number past the tab's end does nothing", t.effect === null);
t = tpress({ tab: 3, index: 0 }, ["enter"], "");
check("enter applies from the current tab", t.effect && t.effect.id === "both");
t = tpress({ tab: 1, index: 0 }, ["escape"], "");
check("escape still closes", t.effect && t.effect.type === "close");
r = N.tabChoose({ tab: 1, index: 0 }, 3, TABS);
check("clicking a card applies that tab's card", r.effect && r.effect.id === "m2" && r.state.tab === 1);
r = N.selectTab({ tab: 0, index: 0 }, TABS, 3, "both");
check("clicking a tab selects it with the current theme preselected", r.state.tab === 3 && r.state.index === 0 && r.effect === null);
check("clicking the open tab or a bad index changes nothing",
      N.selectTab({ tab: 1, index: 2 }, TABS, 1, "").state.index === 2 && N.selectTab({ tab: 1, index: 2 }, TABS, 9, "").state.tab === 1);
r = N.testPick({ tab: 2, index: 0 }, TABS, "m1");
check("test pick off the current tab goes to All", r.state.tab === 0 && r.effect.id === "m1");
r = N.testPick({ tab: 1, index: 0 }, TABS, "m1");
check("test pick on the current tab stays there", r.state.tab === 1 && r.state.index === 1);
check("test pick refuses a theme not offered", N.testPick({ tab: 0, index: 0 }, TABS, "evil").effect === null);

// --- styles
check("each style has its own component",
      N.styleFile("grid") === "ThemePicker.qml" && N.styleFile("list") === "StyleList.qml"
      && N.styleFile("carousel") === "StyleCarousel.qml" && N.styleFile("blades") === "StyleBlades.qml");
check("an absent, unknown or odd style is the grid",
      ["", undefined, null, "fancy", "constructor", "__proto__", "toString"].every(s => N.styleFile(s) === "ThemePicker.qml"));
check("style names are case-insensitive", N.styleFile("Blades") === "StyleBlades.qml");

console.log(`${passes} passed, ${failures} failed`);
process.exit(failures ? 1 : 0);
