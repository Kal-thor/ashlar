// node kwin/power-menu/test.cjs — the KWin side of the power menu, with a fake KWin.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let failures = 0;
function check(name, cond) { console.log((cond ? "PASS " : "FAIL ") + name); if (!cond) failures++; }

function boot() {
    const added = [];
    const ctx = {
        shortcuts: {}, calls: [],
        workspace: { activeWindow: null, windowAdded: { connect: f => added.push(f) } },
        registerShortcut(id, title, key, fn) { ctx.shortcuts[id] = { title, key, fn }; },
        callDBus(...args) { ctx.calls.push(args); },
        print() {},
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "contents/code/main.js"), "utf8"), ctx);
    ctx.add = w => added.forEach(f => f(w));
    return ctx;
}

const k = boot();
check("registers PowerMenu on Meta+X", k.shortcuts.PowerMenu && k.shortcuts.PowerMenu.key === "Meta+X");
check("its title names it for the shortcut editor", /power menu/i.test(k.shortcuts.PowerMenu.title));
k.shortcuts.PowerMenu.fn();
check("the key toggles the menu through the helper",
    JSON.stringify(k.calls) === JSON.stringify([["io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "TogglePowerMenu"]]));
const menu = { caption: "Power menu", keepAbove: false };
k.add(menu);
check("the menu window is kept above and focused", menu.keepAbove === true && k.workspace.activeWindow === menu);
const other = { caption: "Power menu settings - Kate", keepAbove: false };
k.add(other);
check("other windows are left alone", other.keepAbove === false && k.workspace.activeWindow === menu);
process.exit(failures ? 1 : 0);
