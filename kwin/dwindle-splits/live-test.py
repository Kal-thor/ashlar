#!/usr/bin/env python3
"""Opt-in live test for kwin/dwindle-splits (preselect) and stock togglesplit on a temporary desktop, own Konsole windows only.
Refuses a locked session, an open scratchpad or a protected app in a pad (ASHLAR_TEST_PROTECT: comma-separated window classes). D-Bus invokes, not key presses.
Run: python3 kwin/dwindle-splits/live-test.py <new evidence dir>"""
import json, os, subprocess as sp, sys, time, uuid
import tempfile
from pathlib import Path
TMP = Path(os.environ.get('TMPDIR', tempfile.gettempdir()))
TAG = 'splitprobe-' + uuid.uuid4().hex[:8]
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


def inside(r, o, tol=3):
    return r['x'] >= o['x'] - tol and r['y'] >= o['y'] - tol and r['x'] + r['width'] <= o['x'] + o['width'] + tol \
        and r['y'] + r['height'] <= o['y'] + o['height'] + tol

def side(new, anchor):
    """Where the new tile sits relative to the anchor."""
    if abs(new['y'] - anchor['y']) <= 3 and abs(new['height'] - anchor['height']) <= 3:
        return 'right' if new['x'] > anchor['x'] else 'left'
    if abs(new['x'] - anchor['x']) <= 3 and abs(new['width'] - anchor['width']) <= 3:
        return 'down' if new['y'] > anchor['y'] else 'up'
    return '?'

def applied_ms():
    j = cmd('journalctl', '--user', '--since', '1 minute ago', '-o', 'cat', '--no-pager').splitlines()
    hits = [l for l in j if l.startswith('SPLITS: applied') or 'SPLITS: applied' in l]
    return hits[-1] if hits else ''

if cmd('qdbus6', 'org.freedesktop.ScreenSaver', '/ScreenSaver', 'org.freedesktop.ScreenSaver.GetActive') == 'true':
    raise SystemExit('BLOCKED: screen locked; no desktop actions taken')
initial = state()
pads = [w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher'] and w['cls'] not in ('kwin_wayland', 'plasmashell', 'krunner') and w['cls']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):
    raise SystemExit('BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open; no desktop actions taken')
if dbus('/Scripting', 'org.kde.kwin.Scripting.isScriptLoaded', 'ashlar-dwindle-splits') != 'true':
    raise SystemExit('BLOCKED: dwindle-splits is not loaded')
EVID.mkdir(parents=True, exist_ok=False)
original = initial['desktop']
A, B, C, D, E = (TAG + '-' + n for n in 'ABCDE')
try:
    js('workspace.createDesktop(workspace.desktops.length,"Split test"); workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
    time.sleep(.6)
    launch(A); focus(A)
    a0 = g(A)
    check('A is the sole tile (wide)', window(A)['below'] and a0['width'] > a0['height'], a0)
    action('KrohnkiteRotatePart')
    check('togglesplit on a sole tile is a no-op', g(A) == a0, g(A))

    # Wide anchor: stock dwindle would open the next window to the right. Preselect below.
    action('PreselectDown', wait=.3)
    launch(B)
    a1, b1 = g(A), g(B)
    check('preselect down: B opens below A in A\'s old tile', side(b1, a1) == 'down' and inside(a1, a0) and inside(b1, a0),
          {'A': a1, 'B': b1, 'old A': a0, 'log': applied_ms()})

    # B is wide now; preselect left on it, so C goes to B's left instead of the default right.
    focus(B); action('PreselectLeft', wait=.3)
    launch(C)
    b2, c2 = g(B), g(C)
    check('preselect left: C opens left of B in B\'s old tile', side(c2, b2) == 'left' and inside(c2, b1) and inside(b2, b1),
          {'B': b2, 'C': c2, 'old B': b1, 'log': applied_ms()})
    check('A untouched by the B/C split', g(A) == a1, g(A))

    # togglesplit flips C/B's parent split from side-by-side to stacked.
    focus(C); action('KrohnkiteRotatePart')
    b3, c3 = g(B), g(C)
    check('togglesplit (Meta+J action): C/B split flips to vertical', side(b3, c3) in ('up', 'down') and inside(c3, b1) and inside(b3, b1),
          {'before': {'B': b2, 'C': c2}, 'after': {'B': b3, 'C': c3}})
    action('KrohnkiteRotatePart')
    check('togglesplit again restores side by side', g(B) == b2 and g(C) == c2, {'B': g(B), 'C': g(C)})

    # Preselect up on C (tall), opening D above C.
    focus(C); c4 = g(C); action('PreselectUp', wait=.3)
    launch(D)
    c5, d5 = g(C), g(D)
    check('preselect up: D opens above C in C\'s old tile', side(d5, c5) == 'up' and inside(d5, c4) and inside(c5, c4),
          {'C': c5, 'D': d5, 'old C': c4, 'log': applied_ms()})

    # Pressing a preselection twice clears it: E opens with stock dwindle placement.
    focus(D); d6 = g(D); action('PreselectLeft', wait=.3); action('PreselectLeft', wait=.3)
    launch(E)
    d7, e7 = g(D), g(E)
    stock = 'right' if d6['width'] >= d6['height'] else 'down'
    check('cleared preselection: stock placement (' + stock + ')', side(e7, d7) == stock, {'D': d7, 'E': e7})
    sp.run(['spectacle', '-b', '-n', '-f', '-o', str(EVID/'splits.png')], check=False, timeout=15); time.sleep(1.5)
    j = cmd('journalctl', '--user', '--since', '4 minutes ago', '-o', 'cat', '--no-pager')
    errs = [l for l in j.splitlines() if 'ashlar-dwindle-splits' in l and ('Error' in l or 'TypeError' in l)]
    check('no script errors in the journal', not errs, errs[:3])
    (EVID/'splits-log.txt').write_text('\n'.join(l for l in j.splitlines() if 'SPLITS:' in l) + '\n')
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
