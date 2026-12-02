// App rules and saved setups (Hyprland-style window rules + workspaces you can load).
//
// Rules ([Script-ashlar-app-rules] Rules, written by tools/ashlar_rules.py from the
// settings page): the parts KDE's own window rules can't do well here.
//   desktop N    open on desktop N (made if needed) and go there with it, like a
//                Hyprland "workspace N" rule. KDE rules pin desktops by an id that
//                dynamic desktops don't keep, so this script does it by number.
//   sizePercent  float centred at that share of the screen (Krohnkite floats it
//                via the float rule the same tool writes).
//
// Setups ([Script-ashlar-app-rules] Setups): [{name, apps: [{app, cls, desktop, count}]}].
// Loading one moves windows that are already open to their desktops and starts
// what's missing; other windows are left alone and you stay where you are.
//   Meta+O                 picker (the helper shows it; picking invokes Load setup N)
//   "Setups: Load setup N" one action per setup, no key by default

var SETUP_SLOTS = 20;
var LAUNCH_WAIT_MS = 30000;
var KROHNKITE_DELAY_MS = 250;  // Krohnkite's float commit puts a new window back first

var pending = []; // { cls, app, desktop, until } windows a setup is waiting for

function json(key) {
    try {
        var value = JSON.parse(String(readConfig(key, "[]")));
        return Array.isArray(value) ? value : [];
    } catch (e) {
        return [];
    }
}

function after(delayMs, callback) {
    var timer = new QTimer();
    timer.singleShot = true;
    timer.interval = delayMs;
    timer.timeout.connect(callback);
    timer.start();
}

function isApp(window) {
    return window.normalWindow && !window.transient && !window.dialog && !window.deleted;
}

// Same matching as launch-or-focus: .desktop id, class, or the id's last part.
function matches(window, cls, app) {
    var c = String(window.resourceClass || "").toLowerCase();
    var file = String(window.desktopFileName || "").toLowerCase();
    var id = String(app || "").toLowerCase().replace(/\.desktop$/, "");
    var want = String(cls || "").toLowerCase();
    return (want !== "" && (c === want || String(window.resourceName || "").toLowerCase() === want))
        || (id !== "" && (file === id || c === id || c === id.split(".").pop()));
}

function desktop(number) {
    for (var i = workspace.desktops.length; i < number; i++) {
        workspace.createDesktop(i, "Desktop " + (i + 1));
    }
    return workspace.desktops[number - 1];
}

var SETTLE_MS = 100;        // KWin restores the pre-maximize geometry after an unmaximize
var SELF_MAXIMIZE_MS = 3000; // apps that maximize themselves do it right after opening

function centre(window, percent) {
    // Apps that remember being maximized (Gwenview) ignore a new size, and
    // unmaximizing restores their old size afterwards: size them once that's done.
    if (window.maximizeMode && window.setMaximize) {  // 0 = not maximized
        window.setMaximize(false, false);
        after(SETTLE_MS, function () {
            if (!window.deleted && !window.maximizeMode) {
                centre(window, percent);
            }
        });
        return;
    }
    var area = workspace.clientArea(0 /* PlacementArea */, window);
    var width = Math.round(area.width * percent / 100);
    var height = Math.round(area.height * percent / 100);
    window.frameGeometry = {
        x: Math.round(area.x + (area.width - width) / 2),
        y: Math.round(area.y + (area.height - height) / 2),
        width: width,
        height: height
    };
}

function applyRule(window) {
    var rules = json("Rules");
    for (var i = 0; i < rules.length; i++) {
        var rule = rules[i];
        if (!matches(window, rule.cls, rule.app)) {
            continue;
        }
        if (rule.desktop > 0) {
            var target = desktop(rule.desktop);
            window.desktops = [target];
            workspace.currentDesktop = target;
            workspace.activeWindow = window;
        }
        if (rule.sizePercent > 0) {
            var opened = Date.now();
            if (window.maximizedChanged) {
                window.maximizedChanged.connect(function () {
                    if (Date.now() - opened < SELF_MAXIMIZE_MS && window.maximizeMode && !window.deleted) {
                        centre(window, rule.sizePercent);
                    }
                });
            }
            centre(window, rule.sizePercent);
            after(KROHNKITE_DELAY_MS, function () {
                if (!window.deleted) {
                    centre(window, rule.sizePercent);
                }
            });
        }
        return;
    }
}

function claimPending(window) {
    var now = Date.now();
    pending = pending.filter(function (p) { return p.until > now; });
    for (var i = 0; i < pending.length; i++) {
        if (matches(window, pending[i].cls, pending[i].app)) {
            window.desktops = [desktop(pending[i].desktop)];
            pending.splice(i, 1);
            return true;
        }
    }
    return false;
}

function loadSetup(number) {
    var setup = json("Setups")[number - 1];
    if (!setup) {
        return;
    }
    var used = [];
    (setup.apps || []).forEach(function (entry) {
        var count = Math.max(1, entry.count || 1);
        var target = desktop(entry.desktop || 1);
        var open = workspace.windowList().filter(function (w) {
            return isApp(w) && !w.skipPager && used.indexOf(w) === -1 && matches(w, entry.cls, entry.app);
        });
        for (var i = 0; i < count; i++) {
            if (i < open.length) {
                used.push(open[i]);
                open[i].desktops = [target];
            } else {
                pending.push({ cls: entry.cls, app: entry.app, desktop: entry.desktop || 1,
                               until: Date.now() + LAUNCH_WAIT_MS });
                callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "Launch", entry.app);
            }
        }
    });
    print("APPRULES: loaded setup '" + setup.name + "'");
}

workspace.windowAdded.connect(function (window) {
    if (!isApp(window) || window.skipPager) {
        return;
    }
    if (!claimPending(window)) {
        applyRule(window);
    }
});

registerShortcut("SetupPicker", "Setups: Pick a setup to load", "Meta+O", function () {
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "PickSetup");
});
for (var n = 1; n <= SETUP_SLOTS; n++) {
    (function (number) {
        registerShortcut("SetupLoad" + number, "Setups: Load setup " + number, "", function () {
            loadSetup(number);
        });
    })(n);
}

print("APPRULES: loaded, " + json("Rules").length + " rules, " + json("Setups").length + " setups");
