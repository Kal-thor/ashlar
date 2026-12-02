// Zen mode: Meta+Z hides the gaps and the focus border / rounded corners, and
// brings them back. Scope (kwinrc [Script-ashlar-zen] Scope): the whole session
// (default) or only the current desktop.
//
// KWin scripts can't write config files, so the ashlar D-Bus helper does
// the work (tools/ashlar_zen.py): stock Krohnkite gap overrides for a
// "hyprzen" surface, plus ZenDesktops for our patched rounded-corners effect.
// Zen doesn't survive a logout: on load this script asks the helper to undo
// anything left over from a previous KWin session.

var HELPER = ["io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper"];
var maybeOn = true;   // until the helper says otherwise
var syncTimer = null;

function desktopsJson() {
    return JSON.stringify(workspace.desktops.map(function (d) {
        return {id: String(d.id), name: String(d.name)};
    }));
}

function helper(method, args, done) {
    var call = HELPER.concat([method]).concat(args || []);
    if (done) call.push(done);
    callDBus.apply(null, call);
}

function toggle() {
    var desktop = workspace.currentDesktop;
    helper("ZenToggle", [desktop ? String(desktop.id) : "", desktopsJson()], function (on) {
        maybeOn = true;
        print("ZEN: " + (on ? "on" : "off") + " (" + readConfig("Scope", "session") + ")");
    });
}

// Desktops added/removed/renamed, or settings applied: let the helper re-derive
// its config. Debounced; skipped once the helper reports Zen is off.
function sync() {
    if (!maybeOn) return;
    if (!syncTimer) {
        syncTimer = new QTimer();
        syncTimer.singleShot = true;
        syncTimer.interval = 300;
        syncTimer.timeout.connect(function () {
            helper("ZenSync", [desktopsJson()], function (on) { maybeOn = !!on; });
        });
    }
    syncTimer.start();
}

var watched = [];
function watchNames() {
    workspace.desktops.forEach(function (d) {
        var id = String(d.id);
        if (watched.indexOf(id) !== -1) return;
        watched.push(id);
        if (d.nameChanged) d.nameChanged.connect(sync);
    });
}

workspace.desktopsChanged.connect(function () { watchNames(); sync(); });
options.configChanged.connect(sync);
watchNames();

registerShortcut("ZenToggle", "Tiling: Zen Mode (no gaps or borders)", "Meta+Z", toggle);
helper("ZenStartup", [], function (on) {
    maybeOn = !!on;
    print("ZEN: loaded" + (on ? ", still on (script reloaded)" : ""));
});
