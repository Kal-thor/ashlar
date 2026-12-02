import subprocess as sp, time, json, uuid, pathlib
import tempfile
S = pathlib.Path(tempfile.gettempdir())
def q(*a): return sp.run(["qdbus6", *a], capture_output=True, text=True).stdout.strip()
def key(name, wait=0.8): q("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut", name); time.sleep(wait)
def rd(k): return sp.run(["kreadconfig6", "--file", "kwinrc", "--group", "Round-Corners", "--key", k, "--default", "__unset__"], capture_output=True, text=True).stdout.strip()
def wr(k, v):
    sp.run(["kwriteconfig6", "--file", "kwinrc", "--group", "Round-Corners", "--key", k] + (["--delete"] if v == "__unset__" else [str(v)]))
def reconf(): q("org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect", "kwin4_effect_shapecorners"); time.sleep(0.8)
def geom():
    tag = "AB" + uuid.uuid4().hex[:8]; f = S / (tag + ".js")
    f.write_text("workspace.windowList().forEach(function(w){ if (String(w.caption).indexOf('bordertest')===0) print(%r + JSON.stringify({g:w.frameGeometry, active: workspace.activeWindow===w})); });" % tag)
    q("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", str(f), tag); q("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(0.2); q("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", tag)
    out = sp.run(["journalctl", "--user", "-u", "plasma-kwin_wayland.service", "-n", "40", "--no-pager", "-o", "cat"], capture_output=True, text=True).stdout
    r = [json.loads(l.split(tag, 1)[1]) for l in out.splitlines() if tag in l]
    return r[0] if r else None
def border_pixels(png, g):
    # sample the 1px line just inside the top edge, middle half of the window
    x, y, w = int(g["x"] + g["width"] / 4), int(g["y"]) + 1, int(g["width"] / 2)
    out = sp.run(["magick", str(png), "-crop", f"{w}x1+{x}+{y}", "-scale", "8x1!", "-depth", "8", "txt:-"], capture_output=True, text=True).stdout
    return [l.split()[2] for l in out.splitlines()[1:]]
KEYS = ["ActiveOutlineUseCustom", "ActiveOutlineUsePalette", "ActiveOutlinePalette", "ActiveOutlineAlpha", "OutlineColor2", "OutlineIsGradient", "OutlineThickness", "OutlineGradientSpeed", "ActiveOutlineColor2UsePalette", "ActiveOutlinePalette2"]
saved = {k: rd(k) for k in KEYS}
proc = None
try:
    for k, v in [("ActiveOutlineUseCustom", "false"), ("ActiveOutlineUsePalette", "true"), ("ActiveOutlinePalette", "12"), ("ActiveOutlineAlpha", "255"), ("OutlineIsGradient", "true"), ("OutlineThickness", "3"), ("OutlineGradientSpeed", "0"), ("ActiveOutlineColor2UsePalette", "true"), ("ActiveOutlinePalette2", "0"), ("OutlineColor2", "255,0,0")]: wr(k, v)
    reconf(); key("DynamicDesktop5")
    proc = sp.Popen(["konsole", "--separate", "--hide-menubar", "--hide-tabbar", "-p", "tabtitle=bordertest", "-e", "sleep", "300"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    for _ in range(30):
        time.sleep(0.4); g = geom()
        if g and g["active"]: break
    time.sleep(1); g = geom()["g"]
    def sample(name):
        image = S / ("theme-border-" + name + ".png")
        sp.run(["spectacle", "-b", "-n", "-f", "-o", str(image)], check=True, capture_output=True)
        time.sleep(.3)
        return border_pixels(image, g)
    a = sample("a")
    wr("OutlineColor2", "0,255,0"); reconf(); b = sample("b")
    assert a == b, f"Theme second stop must ignore fixed custom colour: {a} != {b}"
    print("PASS second colour follows palette, not stored custom colour")
    wr("ActiveOutlinePalette2", "14"); reconf(); c = sample("c")
    assert b != c, "Switching the second theme role should change the gradient"
    print("PASS changing theme role changes the rendered gradient")
    wr("OutlineIsGradient", "false"); reconf(); d = sample("d")
    assert len(set(d)) <= 2, f"One-colour mode should draw a solid border: {d}"
    print("PASS one-colour mode is solid")
finally:
    if proc: proc.terminate()
    for k, v in saved.items(): wr(k,v)
    reconf(); key("DynamicDesktop1")
    assert all(rd(k) == v for k,v in saved.items())
    print("Original settings restored")
