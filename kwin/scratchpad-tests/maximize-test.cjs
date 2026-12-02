// Offline tests for the scratchpad's maximize handling (runs the real installed
// main.js against the fake KWin): node maximize-test.cjs
//
// Why it exists: a maximized window kept its maximized state inside the pad, so
// KWin forced it back to the whole work area and, once it left the pad again,
// Krohnkite called it NativeMaximized and refused to tile it. It then sat on top,
// neither tiled nor floating.
const assert = require("node:assert/strict");
const { makeWin, setup } = require("./harness.cjs");

const pad = { x: 15, y: 8, width: 970, height: 485 }; // 97% of 1000x500, centred

{ // sent in maximized -> unmaximized and laid out in the pad
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; w.setMaximize(true, true);
  assert.equal(w.maximizeMode, 3);
  t.key("ScratchpadSend");
  t.key("ScratchpadToggle");
  assert.equal(w.maximizeMode, 0, "unmaximized on the way in");
  assert.equal(JSON.stringify(w.frameGeometry), JSON.stringify(pad), "takes its pad tile");
  assert.equal(Object.keys(t.ctx.maximizedBefore).length, 1, "state remembered");
  console.log("PASS maximized window is unmaximized and laid out in the pad");
}

{ // ...and gets it back on the way out, after Krohnkite's pass
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; w.setMaximize(true, true);
  t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  t.ctx.shortcuts.ScratchpadSend.fn(); // take it out, before the timers run
  assert.equal(w.maximizeMode, 0, "still unmaximized while Krohnkite decides");
  assert.equal(t.krohnkiteTiles(w), true, "Krohnkite can tile it");
  t.flush();
  assert.equal(w.maximizeMode, 3, "maximized again once it is out");
  assert.equal(Object.keys(t.ctx.maximizedBefore).length, 0, "state forgotten");
  console.log("PASS the state comes back on the way out, not before");
}

{ // partial maximize survives as itself
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; w.setMaximize(true, false);
  assert.equal(w.maximizeMode, 1);
  t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  assert.equal(w.maximizeMode, 0);
  t.key("ScratchpadSend");
  assert.equal(w.maximizeMode, 1, "vertical-only maximize restored as vertical-only");
  console.log("PASS a vertically maximized window comes back vertically maximized");
}

{ // a window that was not maximized is left alone
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w;
  t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  assert.equal(w.maximizeMode, 0);
  t.key("ScratchpadSend");
  assert.equal(w.maximizeMode, 0, "never maximized by the pad");
  assert.equal(Object.keys(t.ctx.maximizedBefore).length, 0);
  console.log("PASS an ordinary window is never maximized by the pad");
}

const full = { x: 0, y: 0, width: 1000, height: 500 };

{ // Meta+Shift+M inside the pad sticks across close and reopen
  const w = makeWin("org.kde.konsole"); const other = makeWin("kwrite"); const t = setup([w, other]);
  t.ws.activeWindow = w; t.key("ScratchpadSend");
  t.ws.activeWindow = other; t.key("ScratchpadSend");
  t.key("ScratchpadToggle");
  t.ws.activeWindow = w; w.setMaximize(true, true); t.flush(); // KWin's Maximize Window
  t.key("ScratchpadToggle"); // close
  assert.equal(w.minimized, true, "hidden with the pad");
  t.key("ScratchpadToggle"); // reopen
  assert.equal(w.maximizeMode, 3, "still maximized after reopening");
  assert.equal(JSON.stringify(w.frameGeometry), JSON.stringify(full), "keeps the whole work area");
  assert.equal(t.ws.activeWindow, w, "the maximized window gets focus back");
  assert.notEqual(JSON.stringify(other.frameGeometry), JSON.stringify(full), "the other pad window stays tiled");
  console.log("PASS a window maximized in the pad stays maximized after close + reopen");
}

{ // ...and through other layout passes (a new window joining)
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  w.setMaximize(true, true); t.flush();
  const other = makeWin("kwrite"); t.ws.activeWindow = other;
  t.ctx.shortcuts.ScratchpadSend.fn(); t.flush(); // second window -> relayout
  assert.equal(w.maximizeMode, 3, "a relayout leaves it maximized");
  assert.equal(JSON.stringify(w.frameGeometry), JSON.stringify(full));
  console.log("PASS a relayout leaves a pad-maximized window maximized");
}

{ // Meta+Shift+M again puts it back into its tile, and it stays there
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  w.setMaximize(true, true); t.flush();
  w.setMaximize(false, false); t.flush();
  assert.equal(JSON.stringify(w.frameGeometry), JSON.stringify(pad), "back in its pad tile");
  t.key("ScratchpadToggle"); t.key("ScratchpadToggle");
  assert.equal(w.maximizeMode, 0, "stays unmaximized after reopening");
  assert.equal(Object.keys(t.ctx.padMaximized).length, 0);
  console.log("PASS unmaximizing in the pad returns the window to its tile for good");
}

{ // leaving the pad drops the in-pad maximize, so Krohnkite can tile it
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  w.setMaximize(true, true); t.flush();
  t.ctx.shortcuts.ScratchpadSend.fn();
  assert.equal(w.maximizeMode, 0, "unmaximized as it leaves");
  assert.equal(t.krohnkiteTiles(w), true, "Krohnkite can tile it");
  t.flush();
  assert.equal(w.maximizeMode, 0, "not maximized again: it wasn't before the pad");
  assert.equal(Object.keys(t.ctx.padMaximized).length, 0, "state forgotten");
  console.log("PASS taking a pad-maximized window out unmaximizes it for Krohnkite");
}

{ // maximized before the pad AND in it: comes out with its old state
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; w.setMaximize(true, false);
  t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  w.setMaximize(true, true); t.flush();
  t.key("ScratchpadSend");
  assert.equal(w.maximizeMode, 1, "the pre-pad vertical maximize comes back");
  console.log("PASS the pre-pad maximize state still wins on the way out");
}

{ // a pad-maximized window that closes leaves nothing behind
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  w.setMaximize(true, true); t.flush();
  t.close(w);
  assert.equal(Object.keys(t.ctx.padMaximized).length, 0);
  console.log("PASS a closed pad-maximized window leaves no state");
}

{ // closing a pad window leaves no remembered state behind
  const w = makeWin("org.kde.konsole"); const t = setup([w]);
  t.ws.activeWindow = w; w.setMaximize(true, true);
  t.key("ScratchpadSend"); t.key("ScratchpadToggle");
  assert.equal(Object.keys(t.ctx.maximizedBefore).length, 1);
  t.close(w);
  assert.equal(Object.keys(t.ctx.maximizedBefore).length, 0, "forgotten when the window goes");
  console.log("PASS a closed pad window leaves no remembered maximize state");
}

{ // app pads: claiming a maximized running app
  const calc = makeWin("org.kde.kcalc"); const t = setup([calc]);
  calc.setMaximize(true, true);
  t.key("ScratchpadApp1");
  assert.equal(t.calls.includes("Launch:org.kde.kcalc"), false, "claims the running window");
  assert.equal(calc.maximizeMode, 0, "unmaximized when the app pad claims it");
  assert.equal(JSON.stringify(calc.frameGeometry), JSON.stringify({ x: 300, y: 150, width: 400, height: 200 }), "placed in its pad");
  console.log("PASS an app pad unmaximizes the window it claims");
}
