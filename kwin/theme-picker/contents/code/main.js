// Theme picker: Meta+Ctrl+Shift+Space opens (or closes) a grid of Global Theme
// previews; Enter or a click applies one with its extras. The window is a small
// QML program the ashlar helper starts (tools/themepicker/); this script
// owns the key and gives the window keyboard focus (it's started from the
// background, so KWin wouldn't focus it by itself). Which themes it offers:
// the theme library (Theme Manager on the settings page).
//
// Wallpapers of the theme in use (Theme Manager Phase 3): Meta+Ctrl+Shift+W next,
// Meta+Ctrl+Alt+Shift+W previous, in list order, wrapping. The helper runs
// `theme-extras wallpaper next|prev` and shows a small OSD. The optional per-theme
// timer is a QTimer here (no resident process): theme-extras mirrors the theme's
// minutes into [Script-ashlar-theme-picker] WallpaperTimerMinutes (read at load) and, when
// they change, invokes the keyless action WallpaperTimerSync, which re-reads them
// through the helper (a running script can't re-read kwinrc without a reconfigure).

var TITLE = "Theme picker";
var MAX_MINUTES = 24 * 60;

function isPicker(window) {
    return window && String(window.caption) === TITLE;
}

function helper(args) {
    callDBus.apply(null, ["io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper"].concat(args));
}

workspace.windowAdded.connect(function (window) {
    if (isPicker(window)) {
        window.keepAbove = true;
        workspace.activeWindow = window;
    }
});

registerShortcut("ThemePicker", "Theme Picker (Global Themes with previews)", "Meta+Ctrl+Shift+Space", function () {
    helper(["ToggleThemePicker"]);
});

// ---------------------------------------------------------------- wallpaper cycle + timer
var timer = new QTimer();
timer.singleShot = false;
var timerMinutes = 0;

function setTimerMinutes(m) {
    m = Math.floor(Number(m) || 0);
    if (m < 0 || m > MAX_MINUTES) m = 0;
    timerMinutes = m;
    timer.stop();
    if (m > 0) {
        timer.interval = m * 60000;
        timer.start();
    }
    print("THEMEPICKER: wallpaper timer " + (m > 0 ? m + " min" : "off"));
}

function cycle(step, fromTimer) {
    helper(["CycleWallpaper", step, fromTimer]);
    if (!fromTimer && timerMinutes > 0) timer.start();   // a key press restarts the countdown
}

timer.timeout.connect(function () { cycle(1, true); });

registerShortcut("WallpaperNext", "Next Wallpaper of the Theme", "Meta+Ctrl+Shift+W", function () {
    cycle(1, false);
});
registerShortcut("WallpaperPrevious", "Previous Wallpaper of the Theme", "Meta+Ctrl+Alt+Shift+W", function () {
    cycle(-1, false);
});
registerShortcut("WallpaperTimerSync", "Wallpaper Timer: Re-read the Theme's Setting", "", function () {
    helper(["WallpaperTimer", function (minutes) { setTimerMinutes(minutes); }]);
});

setTimerMinutes(readConfig("WallpaperTimerMinutes", 0));
print("THEMEPICKER: loaded");
