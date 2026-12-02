// Session-local MRU; only actual activations establish recency.
var recent = [];
function eligible(w) {
    return w && !w.deleted && w.normalWindow && !w.popupWindow && w.resourceClass
        && !w.skipPager && !w.skipSwitcher
        && (!w.activities || !w.activities.length || w.activities.indexOf(workspace.currentActivity) !== -1);
}
function remember(w) {
    if (!eligible(w)) return;
    recent = recent.filter(function (other) { return other !== w; });
    recent.unshift(w);
}
function jumpLastWindow() {
    // Revalidate on use: a formerly normal window may now be a hidden pad.
    var live = workspace.windowList();
    recent = recent.filter(function (w) { return live.indexOf(w) !== -1 && eligible(w); });
    var target = recent.filter(function (w) { return w !== workspace.activeWindow; })[0];
    if (!target) return;
    if (!target.onAllDesktops && target.desktops.indexOf(workspace.currentDesktop) === -1) {
        var desktop = target.desktops.filter(function (d) { return workspace.desktops.indexOf(d) !== -1; })[0];
        if (!desktop) return;
        workspace.currentDesktop = desktop;
    }
    target.minimized = false;
    workspace.activeWindow = target;
}
var observed = workspace.activeWindow;
workspace.windowRemoved.connect(function (w) {
    recent = recent.filter(function (other) { return other !== w; });
    if (observed === w) observed = null;
});
workspace.windowActivated.connect(function (w) {
    // Taking an active window out of a scratchpad clears its flags without
    // another activation. Recheck it on departure, never while it is hidden.
    if (workspace.windowList().indexOf(observed) !== -1) remember(observed);
    remember(w);
    observed = w;
});
remember(workspace.activeWindow);
registerShortcut("JumpLastWindow", "Jump to Last Window", "Meta+Tab", jumpLastWindow);
