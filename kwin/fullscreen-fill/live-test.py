#!/usr/bin/env python3
"""Opt-in live test for kwin/fullscreen-fill on a temporary desktop, own Konsole windows only.
Refuses a locked session, an open scratchpad or a protected app in a pad (ASHLAR_TEST_PROTECT: comma-separated window classes). D-Bus invokes, not key presses.
Run: python3 kwin/fullscreen-fill/live-test.py <new evidence dir>"""
import json, os, subprocess as sp, sys, time, uuid
import tempfile
from pathlib import Path
TMP = Path(os.environ.get('TMPDIR', tempfile.gettempdir()))
TAG = 'fsprobe-' + uuid.uuid4().hex[:8]
EVID = Path(sys.argv[1]) if len(sys.argv) > 1 else TMP/(TAG + '-evidence')
seq = 0
apps = []
log = []

def cmd(*args):
    return sp.check_output(args, text=True, timeout=20).strip()

def dbus(path, method, *args):
    return cmd('qdbus6', 'org.kde.KWin', path, method, *map(str, args))

def js(code):
    global seq
    seq += 1
    name = TAG + str(seq)
    p = TMP/(name + '.js')
    p.write_text(code)
    dbus('/Scripting', 'org.kde.kwin.Scripting.loadScript', p, name)
    dbus('/Scripting', 'org.kde.kwin.Scripting.start')
    time.sleep(.15)
    for _ in range(10):
        if dbus('/Scripting', 'org.kde.kwin.Scripting.unloadScript', name) != 'true':
            break
    p.unlink()

def state():
    marker = TAG + 'STATE' + str(seq)
    js('print(' + json.dumps(marker) + ''' + JSON.stringify({desktop:workspace.currentDesktop.id,
        active: workspace.activeWindow ? workspace.activeWindow.caption : '',
        windows:workspace.windowList().map(function(w){var g=w.frameGeometry,a=workspace.clientArea(0,w);
        return {caption:w.caption,cls:w.resourceClass,above:w.keepAbove,below:w.keepBelow,pager:w.skipPager,
        switcher:w.skipSwitcher,all:w.onAllDesktops,min:w.minimized,normal:w.normalWindow,max:w.maximizeMode,fs:w.fullScreen,
        geometry:{x:g.x,y:g.y,width:g.width,height:g.height},area:{x:a.x,y:a.y,width:a.width,height:a.height}};})}));''')
    for _ in range(20):
        lines = cmd('journalctl', '--user', '--since', '2 minutes ago', '-o', 'cat', '--no-pager').splitlines()
        hit = [l for l in reversed(lines) if marker in l]
        if hit:
            return json.loads(hit[0].split(marker, 1)[1])
        time.sleep(.1)
    raise RuntimeError('no state line')

def window(title):
    return next(w for w in state()['windows'] if w['caption'].startswith(title))

def action(key, wait=.9):
    cmd('qdbus6', 'org.kde.kglobalaccel', '/component/kwin', 'org.kde.kglobalaccel.Component.invokeShortcut', key)
    time.sleep(wait)

def wjs(title, expr):
    js('(function(){var w=workspace.windowList().filter(function(w){return w.caption.indexOf(' + json.dumps(title)
       + ')===0;})[0]; if(w){' + expr + '}})();')

def focus(title):
    wjs(title, 'workspace.activeWindow=w;')
    time.sleep(.3)

def launch(title):
    p = sp.Popen(['konsole', '--separate', '--hide-menubar', '--hide-tabbar', '-p', 'tabtitle=' + title, '-e', 'sleep', '240'],
                 stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    apps.append(p)
    for _ in range(40):
        time.sleep(.25)
        try:
            w = window(title)
        except StopIteration:
            continue
        if w['max']:   # Konsole sometimes restores a maximized state; start from a tile
            wjs(title, 'w.setMaximize(false,false);'); time.sleep(.8)
        time.sleep(.6)
        return p
    raise RuntimeError('window did not appear: ' + title)

def g(title):
    return window(title)['geometry']

def check(label, ok, detail=''):
    line = ('PASS ' if ok else 'FAIL ') + label + ' ' + json.dumps(detail)
    print(line, flush=True); log.append(line)
    assert ok, label

def union(rs):
    x1 = min(r['x'] for r in rs); y1 = min(r['y'] for r in rs)
    x2 = max(r['x'] + r['width'] for r in rs); y2 = max(r['y'] + r['height'] for r in rs)
    return {'x': x1, 'y': y1, 'width': x2 - x1, 'height': y2 - y1}

if cmd('qdbus6', 'org.freedesktop.ScreenSaver', '/ScreenSaver', 'org.freedesktop.ScreenSaver.GetActive') == 'true':
    raise SystemExit('BLOCKED: screen locked; no desktop actions taken')
initial = state()
pads = [w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher'] and w['cls'] not in ('kwin_wayland', 'plasmashell', 'krunner') and w['cls']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):
    raise SystemExit('BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open; no desktop actions taken')
if dbus('/Scripting', 'org.kde.kwin.Scripting.isScriptLoaded', 'ashlar-fullscreen-fill') != 'true':
    raise SystemExit('BLOCKED: fullscreen-fill is not loaded')
EVID.mkdir(parents=True, exist_ok=False)
original = initial['desktop']
A, B = TAG + '-A', TAG + '-B'
try:
    js('workspace.createDesktop(workspace.desktops.length,"Fullscreen test"); workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
    time.sleep(.6)
    launch(A); launch(B); focus(B)
    ta, tb = g(A), g(B)
    check('two tiles', window(A)['below'] and window(B)['below'] and ta != tb, {'A': ta, 'B': tb})
    out = window(B)['area']

    # --- real fullscreen (Hyprland fullscreen 0) ---
    action('FullscreenToggle')
    w = window(B)
    check('Meta+Shift+F: fullscreen 1920x1080 at 0,0', w['fs'] and w['geometry'] == {'x': 0, 'y': 0, 'width': 1920, 'height': 1080}, w['geometry'])
    check('fullscreen window left the tiled (below) layer', not w['below'], w)
    sp.run(['spectacle', '-b', '-n', '-f', '-o', str(EVID/'fullscreen.png')], check=False, timeout=15); time.sleep(1.5)
    action('FullscreenToggle')
    w = window(B)
    check('Meta+Shift+F again: exact tile restored and tiled', not w['fs'] and w['below'] and w['geometry'] == tb, {'got': w['geometry'], 'tile': tb})
    check('sibling back in its tile', g(A) == ta, g(A))

    # --- fill (Hyprland fullscreen 1) ---
    tiled = union([ta, tb])
    want = out
    action('FillToggle')
    w = window(B)
    check('Meta+F: fill = the whole work area, no gaps', w['geometry'] == want and w['max'] == 3,
          {'got': w['geometry'], 'want': want, 'area': out})
    check('fill keeps the panel visible (inside the work area)', w['geometry']['y'] + w['geometry']['height'] <= out['y'] + out['height'], out)
    time.sleep(1.0)
    check('fill is stable after 1 s', g(B) == want, g(B))
    sp.run(['spectacle', '-b', '-n', '-f', '-o', str(EVID/'fill.png')], check=False, timeout=15); time.sleep(1.5)
    action('FillToggle')
    w = window(B)
    check('Meta+F again: exact tile restored', w['geometry'] == tb and w['max'] == 0 and w['below'], {'got': w['geometry'], 'tile': tb})
    check('sibling back in its tile after fill', g(A) == ta, g(A))

    # --- resize mode / Meta+= on a filled window are ignored ---
    action('FillToggle'); before = g(B)
    action('ResizeWidthGrow'); action('ResizeBothGrow', wait=1.2)
    check('resize keys leave a filled window alone', g(B) == before and window(B)['max'] == 3, g(B))

    # --- desktop switch and back keeps the fill, then restores the tile ---
    js('workspace.currentDesktop=workspace.desktops.filter(function(d){return d.id===' + json.dumps(original) + ';})[0];'); time.sleep(.8)
    js('workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];'); time.sleep(.8)
    focus(B)
    check('fill survives a desktop switch', g(B) == want and window(B)['max'] == 3, g(B))
    # --- fill -> fullscreen -> back to fill -> tile ---
    action('FullscreenToggle')
    check('fullscreen on top of fill', window(B)['fs'] and g(B)['height'] == 1080, g(B))
    action('FullscreenToggle')
    check('leaving fullscreen returns to the fill', g(B) == want and window(B)['max'] == 3, g(B))
    action('FillToggle')
    check('...and the next fill toggle gives the exact tile', g(B) == tb and window(B)['below'], g(B))

    # --- floating window fill ---
    focus(B); action('KrohnkiteToggleFloat', wait=1.2)
    fg = g(B); sole = g(A)
    check('B floats, A takes the whole tiled area', not window(B)['below'] and window(A)['below'], {'B': fg, 'A': sole})
    action('FillToggle')
    check('floating fill = work area', g(B) == want and window(B)['max'] == 3, {'got': g(B), 'want': want})
    action('FillToggle')
    check('floating geometry restored', g(B) == fg and not window(B)['below'], {'got': g(B), 'want': fg})
    action('KrohnkiteToggleFloat', wait=1.2)
    check('retiled into its old slot', g(B) == tb and window(B)['below'], g(B))

    # --- closing a filled window: the sibling gets the space, nothing stale ---
    action('FillToggle')
    apps[1].terminate(); apps[1].wait(timeout=10); time.sleep(1.2)
    check('closing a filled window retiles the rest', g(A) == tiled and window(A)['below'], g(A))
    j = cmd('journalctl', '--user', '--since', '3 minutes ago', '-o', 'cat', '--no-pager')
    errs = [l for l in j.splitlines() if 'ashlar-fullscreen-fill' in l and ('Error' in l or 'TypeError' in l)]
    check('no script errors in the journal', not errs, errs[:3])
finally:
    for p in apps:
        if p.poll() is None:
            p.terminate()
    time.sleep(1)
    js('workspace.currentDesktop=workspace.desktops.filter(function(d){return d.id===' + json.dumps(original) + ';})[0];')
    time.sleep(.6)
    ok = state()['desktop'] == original
    print('restored desktop:', ok)
    (EVID/'results.txt').write_text('\n'.join(log) + f'\nrestored desktop: {ok}\n')
