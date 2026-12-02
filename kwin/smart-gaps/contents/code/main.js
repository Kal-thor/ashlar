registerShortcut("SmartGapsToggle", "Toggle Smart Gaps", "Meta+Shift+Z", function () {
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "SmartGapsToggle");
});
