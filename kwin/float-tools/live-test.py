#!/usr/bin/env python3
"""Opt-in live test for float-tools on a temporary desktop, own Konsole windows only.
Refuses a locked session, an open scratchpad or a protected app in a pad (ASHLAR_TEST_PROTECT: comma-separated window classes). D-Bus invokes, not key presses.
Run: python3 kwin/float-tools/live-test.py"""
import json, os, subprocess as sp, time, uuid
import tempfile
from pathlib import Path
TMP = Path(os.environ.get('TMPDIR', tempfile.gettempdir()))
TAG = 'floatprobe-' + uuid.uuid4().hex[:8]
seq = 0
apps = []

def cmd(*args):
    return sp.check_output(args, text=True).strip()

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
    while dbus('/Scripting', 'org.kde.kwin.Scripting.unloadScript', name) == 'true':
        pass
    p.unlink()

def state():
    marker = TAG + 'STATE' + str(seq)
    js('print(' + json.dumps(marker) + ''' + JSON.stringify({desktop:workspace.currentDesktop.id,
        active: workspace.activeWindow ? workspace.activeWindow.caption : '',
        windows:workspace.windowList().map(function(w){var g=w.frameGeometry,a=workspace.clientArea(0,w);
        return {caption:w.caption,cls:w.resourceClass,above:w.keepAbove,below:w.keepBelow,pager:w.skipPager,
        switcher:w.skipSwitcher,all:w.onAllDesktops,min:w.minimized,normal:w.normalWindow,max:w.maximizeMode,
        geometry:{x:g.x,y:g.y,width:g.width,height:g.height},area:{x:a.x,y:a.y,width:a.width,height:a.height}};})}));''')
    lines = cmd('journalctl', '--user', '--since', '2 minutes ago', '-o', 'cat', '--no-pager').splitlines()
    return json.loads(next(l.split(marker, 1)[1] for l in reversed(lines) if marker in l))

def window(title):
    return next(w for w in state()['windows'] if w['caption'].startswith(title))

def action(key, wait=.8):
    cmd('qdbus6', 'org.kde.kglobalaccel', '/component/kwin', 'org.kde.kglobalaccel.Component.invokeShortcut', key)
    time.sleep(wait)

def focus(title):
    js('workspace.activeWindow=workspace.windowList().filter(function(w){return w.caption.indexOf(' + json.dumps(title) + ')===0;})[0];')
    time.sleep(.2)

def setgeo(title, x, y, w, h):
    js('workspace.windowList().filter(function(w){return w.caption.indexOf(' + json.dumps(title) + ')===0;})[0].frameGeometry={x:%d,y:%d,width:%d,height:%d};' % (x, y, w, h))
    time.sleep(.5)

def launch(title):
    p = sp.Popen(['konsole', '--separate', '--hide-menubar', '--hide-tabbar', '-p', 'tabtitle=' + title, '-e', 'sleep', '180'],
                 stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    apps.append(p); time.sleep(2); return p

def near(g, t, tol=2):
    return all(abs(g[k] - t[k]) <= tol for k in ('x', 'y', 'width', 'height'))

def centred(a, w, h):
    return {'x': a['x'] + round((a['width'] - w) / 2), 'y': a['y'] + round((a['height'] - h) / 2), 'width': w, 'height': h}

def preset(a, p):
    return centred(a, round(a['width'] * p / 100), round(a['height'] * p / 100))

def check(label, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + label + ' ' + str(detail), flush=True)
    assert ok, label

if cmd('qdbus6', 'org.freedesktop.ScreenSaver', '/ScreenSaver', 'org.freedesktop.ScreenSaver.GetActive') == 'true':
    raise SystemExit('BLOCKED: screen locked; no desktop actions taken')
initial = state()
pads = [w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher'] and w['cls'] not in ('kwin_wayland', 'plasmashell', 'krunner') and w['cls']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):
    raise SystemExit('BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open; no desktop actions taken')
original = initial['desktop']
title = TAG + '-A'
try:
    js('workspace.createDesktop(workspace.desktops.length,"Float test"); workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
    time.sleep(.5)
    launch(title)
    w = window(title); focus(title)
    check('new window is tiled (keepBelow)', w['below'], w['geometry'])
    before = w['geometry']; action('FloatCenter')
    check('centre on a tiled window is a no-op', window(title)['geometry'] == before, window(title)['geometry'])
    before = window(title)['geometry']; action('FloatCycleSize')
    check('cycle on a tiled window is a no-op', window(title)['geometry'] == before, window(title)['geometry'])

    # Just floated, then resized at once: Krohnkite's float commit must not win.
    # The starting size is Konsole's remembered one, so accept any centred preset.
    action('KrohnkiteToggleFloat', wait=0); action('FloatCycleSizeBack', wait=1.2)
    w = window(title); a = w['area']
    hit = [p for p in (40, 60, 80) if near(w['geometry'], preset(a, p))]
    check('float then immediate cycle-back lands on a centred preset', not w['below'] and hit, (hit, w['geometry']))
    time.sleep(1)
    check('...and stays there', window(title)['geometry'] == w['geometry'], window(title)['geometry'])
    shot = TMP/(TAG + '-floated.png'); sp.run(['spectacle', '-b', '-n', '-f', '-o', str(shot)], check=False); time.sleep(1.5)
    print('screenshot', shot, flush=True)

    setgeo(title, a['x'] + 40, a['y'] + 60, 700, 450)
    focus(title); action('FloatCenter')
    w = window(title)
    check('centre keeps 700x450 and centres it', near(w['geometry'], centred(a, 700, 450)), w['geometry'])
    check('centre does not pin', not w['above'] and not w['all'] and not w['pager'], (w['above'], w['all'], w['pager']))

    for p in (60, 80, 40, 60):
        action('FloatCycleSize'); g = window(title)['geometry']
        check('cycle forward -> %d%%' % p, near(g, preset(a, p)), g)
    action('FloatCycleSizeBack'); g = window(title)['geometry']
    check('cycle back -> 40%', near(g, preset(a, 40)), g)
    w = window(title)
    check('cycle does not pin', not w['above'] and not w['all'] and not w['pager'] and not w['below'], (w['above'], w['all'], w['pager'], w['below']))

    # Custom list applies after a KWin reconfigure (what the settings page's Apply does).
    old = sp.run(['kreadconfig6', '--file', 'kwinrc', '--group', 'Script-ashlar-float-tools', '--key', 'Sizes'], capture_output=True, text=True).stdout.strip()
    try:
        cmd('kwriteconfig6', '--file', 'kwinrc', '--group', 'Script-ashlar-float-tools', '--key', 'Sizes', '30,90')
        dbus('/KWin', 'org.kde.KWin.reconfigure'); time.sleep(1); focus(title)
        action('FloatCycleSize'); g = window(title)['geometry']
        check('custom list 30,90 after reconfigure: 40% -> 90%', near(g, preset(a, 90)), g)
    finally:
        if old: cmd('kwriteconfig6', '--file', 'kwinrc', '--group', 'Script-ashlar-float-tools', '--key', 'Sizes', old)
        else: cmd('kwriteconfig6', '--file', 'kwinrc', '--group', 'Script-ashlar-float-tools', '--key', 'Sizes', '--delete')
        dbus('/KWin', 'org.kde.KWin.reconfigure'); time.sleep(1)

    js('workspace.windowList().filter(function(w){return w.caption.indexOf(' + json.dumps(title) + ')===0;})[0].setMaximize(true,true);')
    time.sleep(.8); before = window(title)['geometry']
    action('FloatCenter'); action('FloatCycleSize')
    check('maximized window left alone', window(title)['geometry'] == before and window(title)['max'] == 3, window(title)['geometry'])
    js('workspace.windowList().filter(function(w){return w.caption.indexOf(' + json.dumps(title) + ')===0;})[0].setMaximize(false,false);')
    time.sleep(.8)
    action('KrohnkiteToggleFloat')
    check('retiled back by Krohnkite', window(title)['below'], window(title)['geometry'])
finally:
    for p in apps:
        p.terminate()
    time.sleep(1)
    js('workspace.currentDesktop=workspace.desktops.filter(function(d){return d.id===' + json.dumps(original) + ';})[0];')
    time.sleep(.5)
    print('restored desktop:', state()['desktop'] == original)
