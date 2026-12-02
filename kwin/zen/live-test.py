#!/usr/bin/env python3
"""Opt-in live Zen tests. Own Konsole PIDs only; refuses lock/open scratchpad.
Run from project root with python3 kwin/zen/live-test.py.
"""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import ashlar_zen as zen

TMP = Path(os.environ['TMPDIR']) / 'zen'
TMP.mkdir(exist_ok=True)
TAG = 'zenlive-' + uuid.uuid4().hex[:8]
seq = 0
apps = []

def cmd(*args, **kw):
    return sp.check_output([str(a) for a in args], text=True, **kw).strip()

def dbus(path, method, *args):
    return cmd('qdbus6', 'org.kde.KWin', path, method, *args)

def unlocked():
    if cmd('qdbus6','org.freedesktop.ScreenSaver','/ScreenSaver','org.freedesktop.ScreenSaver.GetActive') != 'false':
        raise RuntimeError('BLOCKED: screen locked; no live actions')

def js(code):
    global seq
    unlocked()
    seq += 1
    name = TAG + str(seq)
    p = TMP / (name + '.js')
    p.write_text(code)
    try:
        dbus('/Scripting','org.kde.kwin.Scripting.loadScript', p, name)
        dbus('/Scripting','org.kde.kwin.Scripting.start')
        time.sleep(.2)
    finally:
        dbus('/Scripting','org.kde.kwin.Scripting.unloadScript',name)
        p.unlink(missing_ok=True)

def state():
    marker = TAG + 'STATE' + str(seq)
    js('print(' + json.dumps(marker) + '''+ JSON.stringify({desktop:workspace.currentDesktop.id,
        desktops:workspace.desktops.map(function(d){return {id:d.id,name:d.name};}),
        windows:workspace.windowList().map(function(w){var g=w.frameGeometry,a=workspace.clientArea(0,w);
        return {caption:w.caption,cls:w.resourceClass,normal:w.normalWindow,min:w.minimized,
            pager:w.skipPager,switcher:w.skipSwitcher,task:w.skipTaskbar,below:w.keepBelow,
            desktops:w.desktops.map(function(d){return d.id;}),
            geometry:{x:g.x,y:g.y,width:g.width,height:g.height},area:{x:a.x,y:a.y,width:a.width,height:a.height}};})}));''')
    log = cmd('journalctl','--user','--since','2 minutes ago','-o','cat','--no-pager')
    return json.loads(next(l.split(marker,1)[1] for l in reversed(log.splitlines()) if marker in l))

def window(title):
    return next(w for w in state()['windows'] if w['caption'].startswith(title))

def action():
    unlocked()
    cmd('qdbus6','org.kde.kglobalaccel','/component/kwin','org.kde.kglobalaccel.Component.invokeShortcut','ZenToggle')
    time.sleep(1.2)

def switch(desktop):
    js('workspace.currentDesktop=workspace.desktops.filter(function(d){return d.id===' + json.dumps(desktop) + ';})[0];')
    time.sleep(.7)

def launch(title):
    unlocked()
    p = sp.Popen(['konsole','--separate','--hide-menubar','--hide-tabbar','-p','tabtitle='+title,'-e','sleep','240'],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    apps.append(p)
    time.sleep(1.3)
    return p

def check(label, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + label + ' ' + str(detail), flush=True)
    assert ok, label

def snapshot():
    return {f'{g}/{k}':zen.read(g,k) for g,k in zen.KEYS}

def reconfigure():
    dbus('/KWin','org.kde.KWin.reconfigure'); time.sleep(.9)

def capture(name):
    unlocked()
    cmd('spectacle','-b','-n','-f','-o',TMP / (name+'.png'))

unlocked()
initial = state()
pads = [w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher'] and w['cls']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):
    raise SystemExit('BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open')
if zen.status()['active']:
    raise SystemExit('BLOCKED: Zen already on; turn it off before test')
original = initial['desktop']
original_values = snapshot()
old_scope = zen.read('Script-ashlar-zen','Scope')
battery_keys = ['Animations','Blur','DimInactive','Corners','Notify']
battery_original = {k:zen.read('BatterySaver',k) for k in battery_keys}
battery_tool = ROOT / 'tools/ashlar-battery-saver'
battery_changed = False
try:
    # Reserve two private, occupied desktops. Dynamic desktops may append a spare.
    js('workspace.createDesktop(workspace.desktops.length,"Zen test A"); workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
    a1=TAG+'-A1'; a2=TAG+'-A2'; launch(a1); launch(a2)
    desk_a = state()['desktop']
    before = window(a1)['geometry']; capture('live-before')
    zen.write('Script-ashlar-zen','Scope','session'); reconfigure()
    action()
    w = window(a1)
    check('session Zen removes outer gaps', w['geometry']['y']==w['area']['y'] and (w['geometry']['x']==w['area']['x'] or w['geometry']['x']+w['geometry']['width']==w['area']['x']+w['area']['width']),w['geometry'])
    ws=[window(a1)['geometry'], window(a2)['geometry']]
    check('session Zen removes between gap', abs(ws[0]['x']+ws[0]['width']-ws[1]['x'])<1 or abs(ws[1]['x']+ws[1]['width']-ws[0]['x'])<1, ws)
    check('session zeros both radii and both outline layers', all(zen.read('Round-Corners',k)=='0' for k in zen.BORDER_KEYS))
    check('panel preserved', any(w['cls']=='plasmashell' and w['geometry']['height']<100 for w in state()['windows']))
    capture('live-zen')
    action()
    check('toggle off restores every managed key exactly',snapshot()==original_values)
    check('normal gaps return',window(a1)['geometry']['y']==before['y'] and window(a1)['geometry']['height']==before['height'],window(a1)['geometry'])
    capture('live-restored')
    js('workspace.createDesktop(workspace.desktops.length,"Zen test B"); workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
    b1=TAG+'-B1'; b2=TAG+'-B2'; launch(b1); launch(b2)
    desk_b = state()['desktop']; b_before=window(b1)['geometry']
    zen.write('Script-ashlar-zen','Scope','desktop'); reconfigure()
    switch(desk_a); action()
    check('per-desktop selector contains A only',zen.read('Round-Corners','ZenDesktops')==desk_a)
    check('per-desktop A has zero outer gaps',window(a1)['geometry']['y']==0,window(a1)['geometry'])
    switch(desk_b)
    check('per-desktop B retains its gaps',window(b1)['geometry']['y']==b_before['y'] and window(b1)['geometry']['height']==b_before['height'],window(b1)['geometry'])
    action()
    check('second desktop toggles independently',set(zen.read('Round-Corners','ZenDesktops').split(','))=={desk_a,desk_b})
    action()
    check('second desktop off leaves first on',zen.read('Round-Corners','ZenDesktops')==desk_a)
    switch(desk_a); action()
    check('all desktop toggles off restore exact keys',snapshot()==original_values)
    zen.write('Script-ashlar-zen','Scope','session'); reconfigure()
    # Battery saver owns only enable/unload. Zen owns only radius/outline config.
    bstate=json.loads((Path.home()/'.local/state/ashlar/battery-saver.json').read_text())
    if not bstate['active']:
        for key in battery_keys: zen.write('BatterySaver',key,'true' if key=='Corners' else 'false')
        battery_changed=True
        action()
        cmd(battery_tool,'--on')
        check('saver unloads corners while Zen on',dbus('/Effects','org.kde.kwin.Effects.isEffectLoaded','kwin4_effect_shapecorners')=='false')
        action()
        check('Zen off does not reenable battery-disabled corners',dbus('/Effects','org.kde.kwin.Effects.isEffectLoaded','kwin4_effect_shapecorners')=='false')
        cmd(battery_tool,'--off')
        check('saver off reloads corners with restored Zen config',dbus('/Effects','org.kde.kwin.Effects.isEffectLoaded','kwin4_effect_shapecorners')=='true' and snapshot()==original_values)
        cmd(battery_tool,'--on'); action(); cmd(battery_tool,'--off')
        check('saver-before-Zen reverse order keeps Zen radii zero',zen.read('Round-Corners','Size')=='0')
        action()
        check('reverse order also restores exact config',snapshot()==original_values)
    else:
        print('SKIP battery composition: saver was already active',flush=True)
    # Real C++ KCM save path: disable while Zen is on, then enable.
    action()
    env=dict(os.environ,QT_QPA_PLATFORM='offscreen',KCM_ZEN_ENABLED='0')
    print(cmd(ROOT/'kcm/build-zen/bin/backend_test','zenLiveApply',env=env))
    check('KCM disable restores Zen and unloads script',not zen.status()['active'] and snapshot()==original_values and dbus('/Scripting','org.kde.kwin.Scripting.isScriptLoaded','ashlar-zen')=='false')
    env['KCM_ZEN_ENABLED']='1'
    print(cmd(ROOT/'kcm/build-zen/bin/backend_test','zenLiveApply',env=env))
    check('KCM reenable starts script',dbus('/Scripting','org.kde.kwin.Scripting.isScriptLoaded','ashlar-zen')=='true')
finally:
    zen.set_all(False)
    if battery_changed:
        cmd(battery_tool,'--off')
        for k,v in battery_original.items(): zen.write('BatterySaver',k,v)
    zen.write('Script-ashlar-zen','Scope',old_scope)
    for p in apps:
        if p.poll() is None:
            p.terminate(); p.wait(5)
    reconfigure()
    # Don't switch/unlock if the user locked during the test.
    if cmd('qdbus6','org.freedesktop.ScreenSaver','/ScreenSaver','org.freedesktop.ScreenSaver.GetActive')=='false':
        switch(original)
    print('CLEANUP: own PIDs closed, original desktop/settings restored, Zen off',flush=True)
