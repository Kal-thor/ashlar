// Terminal swallowing (Hyprland's misc:enable_swallow).
//
// A GUI app started from the focused terminal takes the terminal's place: the
// terminal is minimized and the app, which Krohnkite placed next to it, fills
// its tile (exactly so in the Dwindle layout). Closing the app brings the
// terminal back.
//
// "Started from that terminal" = same systemd scope. Everything a terminal runs
// stays in the terminal's app-*.scope, while apps started from the launcher,
// KRunner or another key get a scope of their own. KWin scripts can't read
// that, so the ashlar helper (D-Bus, starts on demand) answers it.
//
// Settings, [Script-ashlar-swallow]:
//   Terminals   window classes that count as terminals
//   Exceptions  window classes that never swallow

var DEFAULT_TERMINALS = "org.kde.konsole,konsole,org.kde.yakuake,alacritty,kitty,foot,footclient,"
    + "org.wezfurlong.wezterm,com.mitchellh.ghostty,xterm,org.gnome.console";
// Krohnkite places the window in windowAdded too; hiding the terminal only
// after that keeps the app in the terminal's slot.
var PLACE_DELAY_MS = 60;

function list(key, fallback) {
    return String(readConfig(key, fallback)).toLowerCase().split(",")
        .map(function (s) { return s.trim(); }).filter(function (s) { return s !== ""; });
}
// Read when used, so a change on the settings page needs no reload.
function terminals() { return list("Terminals", DEFAULT_TERMINALS); }
function exceptions() { return list("Exceptions", ""); }

var swallowed = []; // { terminal, app }
var lastTerminal = null;

function isTerminal(w) {
    return w && terminals().indexOf(String(w.resourceClass).toLowerCase()) !== -1;
}

function canSwallow(app) {
    return app.normalWindow && !app.transient && !app.dialog && app.pid > 0
        && !app.skipPager && !isTerminal(app)
        && exceptions().indexOf(String(app.resourceClass).toLowerCase()) === -1;
}

function canBeSwallowed(terminal) {
    return isTerminal(terminal) && !terminal.deleted && !terminal.minimized && !terminal.skipPager
        && terminal.pid > 0;
}

function unitOf(pid, callback) {
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "UnitOfPid", pid, callback);
}

function after(delayMs, callback) {
    var timer = new QTimer();
    timer.singleShot = true;
    timer.interval = delayMs;
    timer.timeout.connect(callback);
    timer.start();
}

function swallow(terminal, app) {
    after(PLACE_DELAY_MS, function () {
        if (app.deleted || !canBeSwallowed(terminal)) {
            return;
        }
        swallowed.push({ terminal: terminal, app: app });
        terminal.minimized = true;
        workspace.activeWindow = app;
        print("SWALLOW: " + app.resourceClass + " took " + terminal.resourceClass + "'s place");
    });
}

workspace.windowActivated.connect(function (w) {
    if (isTerminal(w)) {
        lastTerminal = w;
    }
});

workspace.windowAdded.connect(function (app) {
    if (!canSwallow(app)) {
        return;
    }
    // Usually still the terminal at this point; otherwise the last one used.
    var terminal = isTerminal(workspace.activeWindow) ? workspace.activeWindow : lastTerminal;
    if (!canBeSwallowed(terminal)) {
        return;
    }
    unitOf(app.pid, function (appUnit) {
        // Only app scopes prove it: a shared session scope means nothing.
        if (String(appUnit).indexOf("app-") !== 0) {
            return;
        }
        unitOf(terminal.pid, function (terminalUnit) {
            if (terminalUnit === appUnit) {
                swallow(terminal, app);
            }
        });
    });
});

workspace.windowRemoved.connect(function (w) {
    for (var i = swallowed.length - 1; i >= 0; i--) {
        var pair = swallowed[i];
        if (pair.terminal === w) {
            swallowed.splice(i, 1); // the terminal went first: nothing to bring back
        } else if (pair.app === w) {
            swallowed.splice(i, 1);
            if (!pair.terminal.deleted) {
                pair.terminal.minimized = false;
                workspace.activeWindow = pair.terminal;
            }
        }
    }
});

print("SWALLOW: loaded, terminals " + terminals().join(",")
      + (exceptions().length ? "; never: " + exceptions().join(",") : ""));
