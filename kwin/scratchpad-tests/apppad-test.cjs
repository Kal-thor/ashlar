// Offline tests for the scratchpad's app pads (runs the real scratchpad main.js
// against a fake KWin): node apppad-test.cjs
const assert = require("node:assert/strict");
const { makeWin, setup } = require("./harness.cjs");
const area = { x: 300, y: 150, width: 400, height: 200 }; // calculator: 40% of 1000x500, centred

{ const t = setup(); assert.equal(t.ctx.shortcuts.ScratchpadApp1.key, "Meta+Alt+C");
  assert.equal(t.ctx.shortcuts.ScratchpadApp2.key, "Meta+Esc"); assert.equal(t.ctx.shortcuts.ScratchpadApp6.key, "");
  console.log("PASS default keys"); }

{ const t = setup();
  t.key("ScratchpadApp1"); assert.deepEqual(t.calls, ["Launch:org.kde.kcalc"]);
  const calc = makeWin("org.kde.kcalc"); t.add(calc);
  assert.equal(calc.skipPager && calc.skipSwitcher && calc.skipTaskbar, true, "marked as a pad window");
  assert.equal(calc.keepAbove, true); assert.equal(calc.minimized, false); assert.equal(JSON.stringify(calc.frameGeometry), JSON.stringify(area));
  assert.equal(t.ws.activeWindow, calc); assert.ok(t.calls.includes("ScratchpadDimOn"));
  console.log("PASS not running: launches, claims the new window, shows it centred over the dim"); }

{ const prev = makeWin("chromium"); const t = setup([prev]); t.ws.activeWindow = prev;
  t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc); t.calls.length = 0;
  t.key("ScratchpadApp1");
  assert.equal(calc.minimized, true); assert.ok(t.calls.includes("ScratchpadDimOff")); assert.equal(t.ws.activeWindow, prev);
  t.key("ScratchpadApp1"); assert.equal(calc.minimized, false); assert.equal(t.ws.activeWindow, calc);
  console.log("PASS key again hides it and returns focus; again shows it"); }

{ const calc = makeWin("org.kde.kcalc"); const t = setup([calc]);
  t.key("ScratchpadApp1"); assert.ok(!t.calls.some(c => c.startsWith("Launch")), "no second copy");
  assert.equal(calc.skipPager, true); assert.equal(calc.minimized, false);
  console.log("PASS already running: takes that window instead of starting another"); }

{ const t = setup(); t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc);
  t.key("ScratchpadApp2"); const mon = makeWin("org.kde.plasma-systemmonitor"); t.add(mon);
  assert.equal(calc.minimized, true, "first pad put away"); assert.equal(mon.minimized, false);
  t.calls.length = 0; t.key("ScratchpadToggle");
  assert.equal(mon.minimized, true, "main pad replaces the app pad"); assert.ok(!t.calls.includes("ScratchpadDimOff"), "dim stays");
  console.log("PASS one pad at a time (app/app and app/main)"); }

{ const t = setup(); t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc);
  t.goto(t.d2); assert.equal(calc.minimized, true);
  t.key("ScratchpadApp1"); assert.ok(calc.desktops.length === 1 && calc.desktops[0] === t.d2, "comes to the desktop you are on"); assert.equal(calc.minimized, false);
  console.log("PASS switching desktops puts it away; it follows you"); }

{ const t = setup(); t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc); t.calls.length = 0;
  t.close(calc); assert.ok(t.calls.includes("ScratchpadDimOff"));
  t.key("ScratchpadApp1"); assert.ok(t.calls.includes("Launch:org.kde.kcalc"), "starts it again");
  console.log("PASS closing the app undims; next press starts it again"); }

{ const t = setup(); t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc);
  t.key("ScratchpadApp1"); calc.minimized = false; t.flush();
  assert.equal(calc.keepAbove, true); assert.equal(t.ws.activeWindow, calc);
  console.log("PASS unhidden by something else (launch-or-focus): shows as a pad"); }

{ const t0 = setup(); t0.key("ScratchpadApp3"); const kw = makeWin("org.kde.kwrite"); t0.add(kw);
  assert.equal(JSON.stringify(kw.frameGeometry), JSON.stringify({ x: 100, y: 50, width: 800, height: 400 }), "others 80%");
  const t1 = setup([], { AppPad3Percent: 50 }); t1.key("ScratchpadApp3"); const kw2 = makeWin("org.kde.kwrite"); t1.add(kw2);
  assert.equal(kw2.frameGeometry.width, 500, "per-pad size setting");
  const t = setup([], { AppPad1: "" }); t.key("ScratchpadApp1"); assert.equal(t.calls.length, 0);
  const t2 = setup([], { AppPad5: "org.kde.kate" }); t2.key("ScratchpadApp5"); assert.deepEqual(t2.calls, ["Launch:org.kde.kate"]);
  console.log("PASS configurable / unused slots"); }

{ const term = makeWin("org.kde.konsole"); const t = setup([term]); t.ws.activeWindow = term;
  t.key("ScratchpadSend"); assert.equal(term.skipPager, true, "main pad still takes windows");
  const t2 = setup(); t2.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t2.add(calc);
  t2.ws.activeWindow = calc; t2.key("ScratchpadSend"); assert.equal(calc.skipPager, true, "app pad window isn't moved to the main pad");
  console.log("PASS Meta+Alt+S still works, and leaves app pad windows alone"); }

{ const calc = makeWin("org.kde.kcalc", { skipPager: true, skipSwitcher: true, skipTaskbar: true, minimized: true });
  const t = setup([calc]); t.key("ScratchpadApp1"); assert.ok(!t.calls.some(c => c.startsWith("Launch")));
  assert.equal(calc.minimized, false); console.log("PASS after a script reload, pad windows go back to their pad"); }

{ const prev = makeWin("chromium"); const t = setup([prev]); t.ws.activeWindow = prev;
  t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc);
  t.key("ScratchpadToggle"); t.key("ScratchpadToggle"); // main pad open, then closed
  assert.equal(calc.minimized, true, "app pad must not pop back up");
  assert.equal(t.ws.activeWindow, prev, "focus goes back to what you had before any pad");
  console.log("PASS opening and closing the main pad over an app pad doesn't bring the app pad back"); }

{ const prev = makeWin("chromium"); const t = setup([prev]); t.ws.activeWindow = prev;
  t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc);
  t.key("ScratchpadApp3"); const kw = makeWin("org.kde.kwrite"); t.add(kw);
  t.key("ScratchpadApp3"); assert.equal(t.ws.activeWindow, prev, "focus goes back past both pads");
  assert.equal(calc.minimized, true); console.log("PASS switching app pads keeps the original window to return to"); }

{ const prev = makeWin("chromium"); const t = setup([prev]); t.ws.activeWindow = prev;
  t.key("ScratchpadApp1"); const calc = makeWin("org.kde.kcalc"); t.add(calc);
  t.goto(t.d2);
  assert.equal(t.ws.currentDesktop, t.d2, "must not be pulled back to the old desktop");
  assert.equal(calc.minimized, true);
  console.log("PASS switching desktops with a pad up stays on the new desktop"); }

// ---- PadRules (per-app rule "open in the scratchpad"), from the settings page ----
{ const prev = makeWin("chromium"); const t = setup([prev], { PadRules: JSON.stringify([{ app: "discord", cls: "discord", pad: "main" }]) });
  t.ws.activeWindow = prev; const d = makeWin("discord"); t.add(d);
  assert.equal(d.skipPager, true, "taken into the main pad"); assert.equal(d.minimized, false, "pad shown");
  assert.equal(t.ws.activeWindow, d); assert.ok(t.calls.includes("ScratchpadDimOn"));
  console.log("PASS rule: app opens in the main scratchpad, which shows"); }

{ const t = setup([], { PadRules: JSON.stringify([{ app: "org.kde.kate", cls: "org.kde.kate", pad: 5 }]), AppPad5: "org.kde.kate" });
  const k = makeWin("org.kde.kate"); t.add(k);
  assert.equal(k.skipPager && k.keepAbove, true); assert.equal(k.minimized, false);
  t.key("ScratchpadApp5"); assert.equal(k.minimized, true, "its key hides it like any app pad");
  console.log("PASS rule: app opens in its own pad, even when started some other way"); }

{ const t = setup([], { PadRules: JSON.stringify([{ app: "org.kde.kate", cls: "org.kde.kate", pad: 5 }]), AppPad5: "org.kde.kate" });
  const k = makeWin("org.kde.kate"); t.add(k); const dlg = makeWin("org.kde.kate", { dialog: true, transient: true }); t.add(dlg);
  const k2 = makeWin("org.kde.kate"); t.add(k2);
  assert.equal(dlg.skipPager, false, "dialogs are left alone"); assert.equal(k2.skipPager, false, "a second window stays normal");
  console.log("PASS rule: only the app's first main window takes the pad"); }

{ const t = setup([], { PadRules: "not json" }); const w = makeWin("discord"); t.add(w);
  assert.equal(w.skipPager, false); console.log("PASS bad PadRules are ignored"); }
