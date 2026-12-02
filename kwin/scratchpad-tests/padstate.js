// One-shot snapshot of what the scratchpad holds (skip-flag windows), the
// current desktop and the active window. Run before any test that opens the pad.
//   id=$(qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript <this file> padstate)
//   qdbus6 org.kde.KWin /Scripting/Script$id org.kde.kwin.Script.run; sleep 0.5
//   qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript padstate
//   journalctl --user -b -u plasma-kwin_wayland.service --since -10s | grep PADSTATE
// Shell surfaces (panel) also carry the skip flags; they are listed as SHELL.
workspace.windowList().forEach(function (w) {
    if (!(w.skipTaskbar && w.skipSwitcher && w.skipPager)) return;
    var kind = (w.normalWindow || w.dialog || w.utility) ? "PAD" : "SHELL";
    print("PADSTATE " + kind + " | " + w.resourceClass + " | " + w.caption + " | keepAbove=" + w.keepAbove +
          " minimized=" + w.minimized + " desktop=" + (w.desktops[0] ? w.desktops[0].name : "all") +
          " size=" + Math.round(w.width) + "x" + Math.round(w.height));
});
print("PADSTATE desktop=" + workspace.currentDesktop.name + " active=" + (workspace.activeWindow ? workspace.activeWindow.caption : "none"));
