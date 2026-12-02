var out = [];
var list = workspace.stackingOrder;
for (var i = 0; i < list.length; i++) {
    var w = list[i];
    if (String(w.caption) === "Power menu" || w === workspace.activeWindow)
        out.push(JSON.stringify({caption: String(w.caption), cls: String(w.resourceClass), active: w === workspace.activeWindow,
            keepAbove: w.keepAbove, keepBelow: w.keepBelow, skipPager: w.skipPager, fullScreen: w.fullScreen, opacity: w.opacity,
            x: w.frameGeometry.x, y: w.frameGeometry.y, w: w.frameGeometry.width, h: w.frameGeometry.height}));
}
print("POWERPROBE " + JSON.stringify({cursor: [workspace.cursorPos.x, workspace.cursorPos.y], desktop: workspace.currentDesktop.x11DesktopNumber, wins: out}));
