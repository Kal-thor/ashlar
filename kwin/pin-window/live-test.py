#!/usr/bin/env python3
"""Opt-in live tests; refuses an open scratchpad or a protected app (ASHLAR_TEST_PROTECT) in a pad. Own windows only."""
import json, os, subprocess as sp, time, uuid
import tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
TMP = Path(os.environ.get('TMPDIR', tempfile.gettempdir()))
TAG = 'pinprobe-' + uuid.uuid4().hex[:8]
seq = 0
apps = []
pad_open = False

def cmd(*args, **kwargs):
    return sp.check_output(args, text=True, **kwargs).strip()

def dbus(path, method, *args):
    return cmd('qdbus6', 'org.kde.KWin', path, method, *map(str,args))

def js(code):
    global seq
    seq += 1
    name = TAG + str(seq)
    p = TMP/(name+'.js')
    p.write_text(code)
    dbus('/Scripting','org.kde.kwin.Scripting.loadScript',p,name)
    dbus('/Scripting','org.kde.kwin.Scripting.start')
    time.sleep(.15)
    dbus('/Scripting','org.kde.kwin.Scripting.unloadScript',name)
    p.unlink()

def state():
    marker = TAG+'STATE'+str(seq)
    js('print('+json.dumps(marker)+''' + JSON.stringify({desktop:workspace.currentDesktop.id,
        desktops:workspace.desktops.map(function(d){return d.id;}), windows:workspace.windowList().map(function(w){
        var g=w.frameGeometry,a=workspace.clientArea(0,w);return {caption:w.caption,cls:w.resourceClass,
        above:w.keepAbove,below:w.keepBelow,pager:w.skipPager,switcher:w.skipSwitcher,task:w.skipTaskbar,
        all:w.onAllDesktops,min:w.minimized,normal:w.normalWindow,desktops:w.desktops.map(function(d){return d.id;}),
        geometry:{x:g.x,y:g.y,width:g.width,height:g.height},area:{x:a.x,y:a.y,width:a.width,height:a.height}};})}));''')
    lines=cmd('journalctl','--user','--since','2 minutes ago','-o','cat','--no-pager').splitlines()
    return json.loads(next(l.split(marker,1)[1] for l in reversed(lines) if marker in l))

def window(title):
    return next(w for w in state()['windows'] if w['caption'].startswith(title))

def action(key):
    cmd('qdbus6','org.kde.kglobalaccel','/component/kwin','org.kde.kglobalaccel.Component.invokeShortcut',key)
    time.sleep(.8)

def focus(title):
    js('workspace.activeWindow=workspace.windowList().filter(function(w){return w.caption.indexOf('+json.dumps(title)+')===0;})[0];')
    time.sleep(.2)

def config(value):
    cmd('kwriteconfig6','--file','kwinrc','--group','Script-krohnkite','--key','soleWindowNoGaps',str(value).lower())
    dbus('/KWin','org.kde.KWin.reconfigure'); time.sleep(1)

def launch(title):
    p=sp.Popen(['konsole','--separate','--hide-menubar','--hide-tabbar','-p','tabtitle='+title,'-e','sleep','180'],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    apps.append(p); time.sleep(1.5); return p

def check(label, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ')+label+' '+str(detail),flush=True)
    assert ok,label

if cmd('qdbus6','org.freedesktop.ScreenSaver','/ScreenSaver','org.freedesktop.ScreenSaver.GetActive') == 'true':
    raise SystemExit('BLOCKED: screen locked; no desktop actions taken')
initial=state()
pads=[w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher'] and w['cls'] not in ('kwin_wayland', 'plasmashell', 'krunner') and w['cls']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):
    raise SystemExit('BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open; no desktop actions taken')
original=initial['desktop']
oldgap=cmd('kreadconfig6','--file','kwinrc','--group','Script-krohnkite','--key','soleWindowNoGaps','--default','false')
title=TAG+'-A'; title2=TAG+'-B'
try:
    js('workspace.createDesktop(workspace.desktops.length,"Pin test"); workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
    a=launch(title)
    config(False)
    config(True)
    time.sleep(3)
    w=window(title); check('sole tile fills work area',w['geometry']==w['area'],w['geometry'])
    config(False)
    w=window(title); check('normal gaps return when disabled',w['geometry']['width']<w['area']['width'],w['geometry'])
    config(True)
    b=launch(title2)
    w=window(title); check('second tile restores outer gaps',w['geometry']['x']>w['area']['x'],w['geometry'])
    b.terminate(); b.wait(5); time.sleep(1)
    w=window(title); check('closing second tile removes gaps again',w['geometry']==w['area'],w['geometry'])
    b=launch(title2)  # Keep the source desktop occupied while the pin visits another.
    focus(title); before=window(title); action('PinWindow'); w=window(title)
    check('pin tile above/all/taskbar visible',w['above'] and w['all'] and w['pager'] and not w['task'] and not w['switcher'],w)
    check('pin tile resized',abs(w['geometry']['width']-w['area']['width']*.6)<4,w['geometry'])
    js('workspace.currentDesktop=workspace.desktops.filter(function(d){return d.id==='+json.dumps(original)+';})[0];')
    w=window(title); check('pin survives desktop switch',w['all'] and w['above'])
    focus(title); action('PinWindow'); w=window(title)
    check('unpin restores original desktops',w['desktops']==before['desktops'] and not w['all'] and not w['pager'] and not w['above'],w)
    focus(title); action('KrohnkiteToggleFloat'); before=window(title); action('PinWindow'); action('PinWindow'); w=window(title)
    check('manual float survives round trip',not w['below'] and not w['pager'] and w['geometry']==before['geometry'],w['geometry'])
    focus(title); action('ScratchpadSend'); action('ScratchpadToggle'); pad_open=True
    focus(title); before=window(title); action('PinWindow'); w=window(title)
    check('pin ignores actual scratchpad window',w['pager'] and w['switcher'] and w['task'] and w['all']==before['all'])
    action('ScratchpadSend'); action('ScratchpadToggle'); pad_open=False
    focus(title)
    if not window(title)['below']: action('KrohnkiteToggleFloat')
    action('PinWindow')
    env=dict(os.environ,QT_QPA_PLATFORM='offscreen',KCM_PIN_ENABLED='0')
    print(cmd(str(ROOT/'kcm/build/bin/backend_test'),'pinLiveApply',env=env))
    check('KCM disables runtime',dbus('/Scripting','org.kde.kwin.Scripting.isScriptLoaded','ashlar-pin-window')=='false')
    w=window(title); check('KCM disable restores pinned window',not w['all'] and not w['pager'] and not w['above'],w)
finally:
    if pad_open: action('ScratchpadToggle')
    for p in apps:
        if p.poll() is None: p.terminate(); p.wait(5)
    config(oldgap=='true')
    env=dict(os.environ,QT_QPA_PLATFORM='offscreen',KCM_PIN_ENABLED='1')
    print(cmd(str(ROOT/'kcm/build/bin/backend_test'),'pinLiveApply',env=env))
    js('workspace.currentDesktop=workspace.desktops.filter(function(d){return d.id==='+json.dumps(original)+';})[0];')
    check('KCM re-enables runtime',dbus('/Scripting','org.kde.kwin.Scripting.isScriptLoaded','ashlar-pin-window')=='true')
    print('CLEANUP: own processes closed, original desktop/gaps restored; pin enabled',flush=True)
