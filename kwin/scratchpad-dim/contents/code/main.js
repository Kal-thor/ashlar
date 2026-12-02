"use strict";

// Darkens everything behind the scratchpad and fades its windows in and out, drawn
// per frame by the compositor so it stays smooth. The scratchpad script drives this
// through two hidden shortcuts, because effects and scripts share no state.

var brightness = 0.45;
var fadeMs = 100;

var isShown = false;

// Settings live in System Settings > Window Management > Desktop Effects.
function loadConfig() {
    brightness = effect.readConfig("BackgroundBrightness", 45) / 100;
    fadeMs = effect.readConfig("FadeDuration", 100);
}

// Scratchpad windows are the only ones the script marks this way. Effects cannot
// read skipTaskbar, so the script's other marker is not usable here.
function isScratchpadWindow(window) {
    return window.keepAbove && window.skipSwitcher;
}

function shouldDim(window) {
    if (!isShown || isScratchpadWindow(window)) {
        return false;
    }
    if (window.windowClass.indexOf("krunner") !== -1) {
        return false; // the launcher has to stay readable above the dim
    }
    return window.normalWindow || window.desktopWindow || window.dock;
}

function dim(window) {
    if (window.scratchpadDim) {
        if (redirect(window.scratchpadDim, Effect.Forward, Effect.DontTerminate)) {
            return;
        }
        cancel(window.scratchpadDim);
    }
    if (window.visible) {
        window.scratchpadDim = set({
            window: window,
            duration: animationTime(fadeMs),
            keepAlive: false,
            animations: [{ type: Effect.Brightness, to: brightness }]
        });
    }
}

// Reverses the animation rather than cancelling it. Animations only advance when
// KWin paints and it only paints on change, so on an idle screen this one stalls
// until something else redraws. The caller has to request a repaint to start it.
function undim(window) {
    if (!window.scratchpadDim) {
        return;
    }
    if (redirect(window.scratchpadDim, Effect.Backward, Effect.TerminateAtSource)) {
        return;
    }
    cancel(window.scratchpadDim);
    delete window.scratchpadDim;
}

function fadeWindow(window, from, to) {
    if (window.scratchpadFade) {
        cancel(window.scratchpadFade);
    }
    window.scratchpadFade = animate({
        window: window,
        duration: animationTime(fadeMs),
        curve: QEasingCurve.InOutSine,
        animations: [{ type: Effect.Opacity, from: from, to: to }]
    });
}

// Animations keep a minimized window painted until they end, so hiding can fade
// too. Scratchpad windows and their popups are marked by skipping the switcher.
function watch(window) {
    window.minimizedChanged.connect(function () {
        if ((window.normalWindow || window.dialog || window.utility) && window.skipSwitcher) {
            if (window.minimized) {
                fadeWindow(window, 1, 0);
            } else {
                fadeWindow(window, 0, 1);
            }
        }
    });
}

function update(window) {
    if (shouldDim(window)) {
        dim(window);
    } else {
        undim(window);
    }
}

function updateAll() {
    var windows = effects.stackingOrder;
    for (var i = 0; i < windows.length; i++) {
        update(windows[i]);
    }
}

loadConfig();
effect.configChanged.connect(loadConfig);
effects.stackingOrder.forEach(watch);
effects.windowAdded.connect(function (window) {
    watch(window);
    update(window);
});
effects.windowActivated.connect(updateAll);
effects.desktopChanged.connect(updateAll);

registerShortcut("ScratchpadDimOn", "Scratchpad: Dim Background (internal)", "", function () {
    isShown = true;
    updateAll();
});

registerShortcut("ScratchpadDimOff", "Scratchpad: Undim Background (internal)", "", function () {
    isShown = false;
    updateAll();
    effects.addRepaintFull(); // see undim
});
