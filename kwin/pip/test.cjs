// Offline tests for PiP pinning: node test.cjs
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const SRC = __dirname + "/contents/code/main.js";

function signal() { const fns = []; const s = (...a) => fns.forEach(f => f(...a)); s.connect = f => fns.push(f); return s; }
function setup(config = {}) {
    const timers = [];
    const ws = { windowAdded: signal(), windowList: () => [], currentDesktop: {}, activeScreen: {},
        clientArea: () => ({ x: 0, y: 0, width: 2000, height: 1000 }) };
    const ctx = { workspace: ws, print() {}, readConfig: (k, d) => (k in config ? config[k] : d),
        QTimer: function () { this.timeout = { connect: f => (this.f = f) }; this.start = () => timers.push(this.f); } };
    vm.runInNewContext(fs.readFileSync(SRC, "utf8"), ctx);
    const flush = () => { while (timers.length) timers.shift()(); };
    return { ws, flush, add: w => { ws.windowAdded(w); flush(); } };
}
function win(caption, extra = {}) {
    const w = Object.assign({ normalWindow: true, dialog: false, utility: false, caption, resourceClass: "firefox",
        onAllDesktops: false, keepAbove: false, minimized: false, deleted: false, output: {},
        frameGeometry: { x: 500, y: 300, width: 640, height: 360 } }, extra);
    w.captionChanged = signal(); w.keepAboveChanged = signal(); w.interactiveMoveResizeFinished = signal();
    return w;
}
const json = o => JSON.stringify(o);

{ const t = setup(); const w = win("Picture-in-Picture"); t.add(w);
  assert.equal(w.onAllDesktops, true); assert.equal(w.keepAbove, true);
  // 25% of 2000 wide = 500, keeps 16:9 -> 281; bottom-right with 16px margin
  assert.equal(json(w.frameGeometry), json({ x: 1484, y: 703, width: 500, height: 281 }));
  console.log("PASS pinned: all desktops, on top, bottom-right corner, keeps the video's shape"); }

{ const t = setup(); const w = win("Picture in picture", { resourceClass: "chromium" }); t.add(w);
  assert.equal(w.keepAbove, true); console.log("PASS Chromium's spelling too"); }

{ const t = setup(); const w = win("Mozilla Firefox"); t.add(w);
  assert.equal(w.keepAbove, false); assert.equal(w.onAllDesktops, false);
  w.caption = "Picture-in-Picture"; w.captionChanged(); t.flush();
  assert.equal(w.keepAbove, true); console.log("PASS ordinary windows untouched; a title set later still counts"); }

{ const t = setup({ Corner: "top-left", SizePercent: 20, Margin: 30 }); const w = win("Picture-in-Picture"); t.add(w);
  assert.equal(json(w.frameGeometry), json({ x: 30, y: 30, width: 400, height: 225 }));
  console.log("PASS corner, size and margin settings"); }

{ const t = setup(); const w = win("Picture-in-Picture"); t.add(w);
  w.keepAbove = false; w.keepAboveChanged(); t.flush(); assert.equal(w.keepAbove, true, "re-pinned after Krohnkite resets the layer");
  w.frameGeometry = { x: 10, y: 10, width: 300, height: 169 }; w.interactiveMoveResizeFinished(); t.flush();
  w.caption = "Picture-in-Picture"; w.captionChanged(); t.flush();
  assert.equal(json(w.frameGeometry), json({ x: 10, y: 10, width: 300, height: 169 }), "where you dragged it stays");
  console.log("PASS stays on top; moving it yourself is respected"); }

{ const t = setup({ Titles: "My Player" }); const w = win("My Player - mpv"); t.add(w);
  assert.equal(w.keepAbove, true); const d = win("Picture-in-Picture"); t.add(d); assert.equal(d.keepAbove, false);
  console.log("PASS custom title list"); }
