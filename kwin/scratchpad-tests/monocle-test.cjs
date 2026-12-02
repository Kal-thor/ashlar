// Offline tests for Monocle inside the scratchpad (Meta+M routed through the pad):
// node monocle-test.cjs
const assert = require("node:assert/strict");
const { makeWin, setup } = require("./harness.cjs");

const pad = { x: 15, y: 8, width: 970, height: 485 }; // 97% of 1000x500, centred
const rect = w => JSON.stringify(w.frameGeometry);

function padWith(count, config = {}) {
    const wins = [];
    for (let i = 0; i < count; i++) wins.push(makeWin("org.kde.konsole", { desktopFileName: "k" + i }));
    const t = setup(wins, config);
    wins.forEach(w => { t.ws.activeWindow = w; t.key("ScratchpadSend"); });
    t.key("ScratchpadToggle");
    return Object.assign(t, { wins });
}

{ const t = setup(); assert.ok(t.ctx.shortcuts.ScratchpadMonocle, "the wrapper is registered");
  assert.equal(t.ctx.shortcuts.ScratchpadMonocle.key, "", "no default key: tools/ashlar-pad-monocle-key binds Meta+M");
  console.log("PASS the Monocle wrapper exists with no default key"); }

{ // pad closed: Krohnkite keeps Meta+M
  const w = makeWin("org.kde.konsole"); const t = setup([w]); t.ws.activeWindow = w;
  t.key("ScratchpadMonocle");
  assert.deepEqual(t.calls.filter(c => c === "KrohnkiteMonocleLayout"), ["KrohnkiteMonocleLayout"]);
  console.log("PASS with the pad closed it hands Meta+M to Krohnkite");
}

{ // pad open but empty: still Krohnkite's (routed() needs a shown window)
  const t = setup(); t.key("ScratchpadToggle"); t.calls.length = 0;
  t.key("ScratchpadMonocle");
  assert.ok(t.calls.includes("KrohnkiteMonocleLayout"), "an empty pad is not a layout");
  console.log("PASS an open but empty pad still hands the key over");
}

{ // pad open with windows: every window fills the pad area, and back again
  const t = padWith(2);
  assert.notEqual(rect(t.wins[0]), rect(t.wins[1]), "two tiles to start with");
  t.calls.length = 0;
  t.key("ScratchpadMonocle");
  assert.ok(!t.calls.includes("KrohnkiteMonocleLayout"), "the desktop behind it is left alone");
  assert.equal(rect(t.wins[0]), JSON.stringify(pad));
  assert.equal(rect(t.wins[1]), JSON.stringify(pad));
  t.key("ScratchpadMonocle");
  assert.notEqual(rect(t.wins[0]), rect(t.wins[1]), "tiles are back");
  console.log("PASS Monocle fills the pad with every window and toggles back");
}

{ // focus keys cycle, since every window has the same rect
  const t = padWith(3);
  t.key("ScratchpadMonocle");
  t.ws.activeWindow = t.wins[0];
  t.key("ScratchpadFocusRight"); assert.equal(t.ws.activeWindow, t.wins[1]);
  t.key("ScratchpadFocusDown"); assert.equal(t.ws.activeWindow, t.wins[2]);
  t.key("ScratchpadFocusDown"); assert.equal(t.ws.activeWindow, t.wins[0], "wraps round");
  t.key("ScratchpadFocusLeft"); assert.equal(t.ws.activeWindow, t.wins[2], "and back the other way");
  console.log("PASS the focus keys cycle through the pad in Monocle");
}

{ // a single window: the focus keys do nothing rather than throw
  const t = padWith(1);
  t.key("ScratchpadMonocle");
  t.key("ScratchpadFocusRight");
  assert.equal(t.ws.activeWindow, t.wins[0]);
  assert.equal(rect(t.wins[0]), JSON.stringify(pad));
  console.log("PASS one window in Monocle is a no-op for the focus keys");
}

{ // move keys reorder, resize keys are a no-op
  const t = padWith(2);
  t.key("ScratchpadMonocle");
  t.ws.activeWindow = t.wins[0];
  t.key("ScratchpadMoveRight");
  t.key("ScratchpadGrowWidth"); t.key("ScratchpadShrinkHeight");
  assert.equal(rect(t.wins[0]), JSON.stringify(pad), "resize cannot break the full-pad rect");
  assert.equal(rect(t.wins[1]), JSON.stringify(pad));
  t.key("ScratchpadMonocle");
  assert.notEqual(rect(t.wins[0]), rect(t.wins[1]), "the order change shows in the tiles");
  console.log("PASS move reorders and resize is ignored in Monocle");
}

{ // closing the pad forgets Monocle (session only, back to the Layout setting)
  const t = padWith(2);
  t.key("ScratchpadMonocle");
  assert.equal(t.ctx.padMonocle, true);
  t.key("ScratchpadToggle");  // closes
  assert.equal(t.ctx.padMonocle, false, "forgotten when the pad closes");
  t.key("ScratchpadToggle");  // reopens
  assert.notEqual(rect(t.wins[0]), rect(t.wins[1]), "reopens with the configured layout");
  console.log("PASS Monocle is session-only and never written to the config");
}

{ // spiral pads get Monocle too
  const t = padWith(2, { Layout: "spiral" });
  t.key("ScratchpadMonocle");
  assert.equal(rect(t.wins[0]), JSON.stringify(pad));
  assert.equal(rect(t.wins[1]), JSON.stringify(pad));
  console.log("PASS Monocle works with the spiral pad layout as well");
}
