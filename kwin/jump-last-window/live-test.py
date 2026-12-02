#!/usr/bin/env python3
"""Opt-in own-window tests. Guards first, exact managed-key/desktop restore finally."""
import json, os, subprocess as sp, time, uuid, configparser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
TMP=Path(os.environ['TMPDIR']); TAG='jump-layout-'+uuid.uuid4().hex[:8]; seq=0; apps=[]
EVIDENCE=Path(os.environ.get('NAV_LAYOUT_EVIDENCE',str(TMP/TAG)));EVIDENCE.mkdir(exist_ok=False)
def cmd(*args,**kw): return sp.check_output([str(a) for a in args],text=True,**kw).strip()
def dbus(path,method,*args):return cmd('qdbus6','org.kde.KWin',path,method,*args)
def js(code):
 global seq
 seq+=1; name=TAG+str(seq); p=TMP/(name+'.js');p.write_text(code)
 try:
  dbus('/Scripting','org.kde.kwin.Scripting.loadScript',p,name);dbus('/Scripting','org.kde.kwin.Scripting.start');time.sleep(.12)
 finally:
  dbus('/Scripting','org.kde.kwin.Scripting.unloadScript',name);p.unlink(missing_ok=True)
def state():
 marker=TAG+'STATE'+str(seq)
 js('print('+json.dumps(marker)+''' + JSON.stringify({desktop:workspace.currentDesktop.id,active:workspace.activeWindow?String(workspace.activeWindow.internalId):null,
 desktops:workspace.desktops.map(d=>({id:d.id,name:d.name})),windows:workspace.windowList().map(w=>({id:String(w.internalId),caption:w.caption,cls:w.resourceClass,normal:w.normalWindow,pager:w.skipPager,switcher:w.skipSwitcher,min:w.minimized,above:w.keepAbove,all:w.onAllDesktops,desktops:w.desktops.map(d=>d.id),geometry:w.frameGeometry}))}));''')
 lines=cmd('journalctl','--user','--since','3 minutes ago','-o','cat','--no-pager').splitlines()
 return json.loads(next(l.split(marker,1)[1] for l in reversed(lines) if marker in l))
def check(label,ok,detail=''):
 print(('PASS ' if ok else 'FAIL ')+label+' '+str(detail),flush=True);assert ok,label

def action(name):
 cmd('qdbus6','org.kde.kglobalaccel','/component/kwin','org.kde.kglobalaccel.Component.invokeShortcut',name);time.sleep(.7)
def focus(title):
 js('var w=workspace.windowList().filter(w=>w.caption.indexOf('+json.dumps(title)+')===0)[0];if(!w.onAllDesktops&&w.desktops.length)workspace.currentDesktop=w.desktops[0];w.minimized=false;workspace.activeWindow=w;');time.sleep(.3)
def window(title):return next(w for w in state()['windows'] if w['caption'].startswith(title))
def active(title):
 s=state();return any(w['id']==s['active'] and w['caption'].startswith(title) for w in s['windows'])
def launch(title):
 p=sp.Popen(['konsole','--separate','--hide-menubar','--hide-tabbar','-p','tabtitle='+title,'-e','sleep','240'],stdout=sp.DEVNULL,stderr=sp.DEVNULL);apps.append(p);time.sleep(1.4);return p

def write(group,key,value):
 args=['kwriteconfig6','--file','kwinrc','--group',group,'--key',key]
 cmd(*args,*(['--delete'] if value is None else [str(value)]))
def reconfigure():dbus('/KWin','org.kde.KWin.reconfigure');time.sleep(1.2)
def parse():
 c=configparser.ConfigParser(interpolation=None,strict=False);c.optionxform=str;c.read(Path.home()/'.config/kwinrc');return c
if cmd('qdbus6','org.freedesktop.ScreenSaver','/ScreenSaver','org.freedesktop.ScreenSaver.GetActive')=='true':raise SystemExit('BLOCKED: screen locked')
initial=state();(EVIDENCE/'initial.json').write_text(json.dumps(initial,indent=2))
pads=[w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):raise SystemExit('BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open')
initial_config=parse();(EVIDENCE/'kwinrc.before').write_bytes((Path.home()/'.config/kwinrc').read_bytes())
managed=[('Script-ashlar-dynamic-desktops','Dynamic'),('Script-krohnkite','screenDefaultLayout'),('Script-krohnkite','layoutPerDesktop')]
saved={(g,k):initial_config.get(g,k,fallback=None) for g,k in managed}
A=TAG+'-A';B=TAG+'-B';C=TAG+'-C';testdesk=TAG+' dwindle';otherdesk=TAG+' monocle';pad_sent=False
try:
 write('Script-ashlar-dynamic-desktops','Dynamic','false')
 js('workspace.createDesktop(workspace.desktops.length,'+json.dumps(testdesk)+');workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
 a=launch(A);b=launch(B)
 focus(A);focus(B);action('JumpLastWindow');check('jump B to A',active(A));action('JumpLastWindow');check('jump A to B',active(B))
 js('workspace.windowList().filter(w=>w.caption.indexOf('+json.dumps(A)+')===0)[0].minimized=true;');action('JumpLastWindow');check('ordinary minimized target restored',active(A) and not window(A)['min'])
 # A becomes a real hidden main scratchpad; it must be pruned despite its old MRU entry.
 action('ScratchpadSend');pad_sent=True;time.sleep(.5)
 if not window(A)['min']:action('ScratchpadToggle')
 focus(B);c=launch(C);focus(B);focus(C);action('JumpLastWindow');check('hidden scratchpad never revived',active(B) and window(A)['min'])
 focus(C);focus(B);c.terminate();c.wait(5);time.sleep(.8);action('JumpLastWindow');check('closed target ignored; hidden pad remains hidden',window(A)['min'])
 # Take only our own window back out of the real scratchpad.
 action('ScratchpadToggle');focus(A);action('ScratchpadSend');pad_sent=False
 # Close the empty overlay if it is still open; desktop switch below also closes it.
 js('workspace.createDesktop(workspace.desktops.length,'+json.dumps(otherdesk)+');var d=workspace.desktops[workspace.desktops.length-1];workspace.windowList().filter(w=>w.caption.indexOf('+json.dumps(A)+')===0)[0].desktops=[d];workspace.currentDesktop=d;')
 focus(A);focus(B);check('cross-desktop test starts on B',active(B));action('JumpLastWindow');check('jump follows target desktop',active(A) and state()['desktop']==window(A)['desktops'][0]);action('JumpLastWindow');check('cross-desktop jump alternates back',active(B))
 # Test KCM Apply both ways; normal Alt+Tab must stay KDE's throughout.
 alt_key=str(0x08000000|0x01000001)
 alt_owner=cmd('qdbus6','org.kde.kglobalaccel','/kglobalaccel','org.kde.KGlobalAccel.action',alt_key)
 check('normal Alt+Tab belongs to KDE',alt_owner.splitlines()[:2]==['kwin','Walk Through Windows'])
 for enabled in ('0','1'):
  env=dict(os.environ,QT_QPA_PLATFORM='offscreen',KCM_JUMP_ENABLED=enabled)
  print(cmd(ROOT/'kcm/build-zen/bin/backend_test','jumpLiveApply',env=env))
  check('KCM jump runtime '+enabled,dbus('/Scripting','org.kde.kwin.Scripting.isScriptLoaded','ashlar-jump-last-window')==('true' if enabled=='1' else 'false'))
  check('Alt+Tab unchanged '+enabled,cmd('qdbus6','org.kde.kglobalaccel','/kglobalaccel','org.kde.KGlobalAccel.action',alt_key)==alt_owner)
  if enabled=='0':
   before=state()['active'];action('JumpLastWindow');check('disabled jump cannot move focus',state()['active']==before)
 # Native per-desktop defaults; all other selectors/settings are retained.
 old=saved[('Script-krohnkite','screenDefaultLayout')] or ''
 rules=':'+testdesk+':binaryTree,:'+otherdesk+':monocle'+(','+old if old else '')
 write('Script-krohnkite','screenDefaultLayout',rules);write('Script-krohnkite','layoutPerDesktop','true');reconfigure()
 # B plus another own window on first desktop: Dwindle gives distinct half tiles.
 focus(B);c=launch(C);time.sleep(.7);wb=window(B);wc=window(C)
 check('native Dwindle gives separate tiles',wb['geometry']!=wc['geometry'],[wb['geometry'],wc['geometry']])
 js('var d=workspace.desktops.filter(d=>d.name==='+json.dumps(otherdesk)+')[0];workspace.windowList().filter(w=>w.caption.indexOf('+json.dumps(C)+')===0)[0].desktops=[d];workspace.currentDesktop=d;');time.sleep(1)
 wa=window(A);wc=window(C);check('native Monocle shares a full tile',wa['geometry']==wc['geometry'],[wa['geometry'],wc['geometry']])
 # Recreate a disposable desktop with the same name and a new UUID.
 js('var old=workspace.desktops.filter(d=>d.name==='+json.dumps(testdesk)+')[0];var target=workspace.currentDesktop;workspace.windowList().filter(w=>w.caption.indexOf('+json.dumps(B)+')===0)[0].desktops=[target];workspace.removeDesktop(old);workspace.createDesktop(workspace.desktops.length,'+json.dumps(testdesk)+');var d=workspace.desktops[workspace.desktops.length-1];workspace.windowList().filter(w=>w.caption.indexOf('+json.dumps(B)+')===0||w.caption.indexOf('+json.dumps(C)+')===0).forEach(w=>w.desktops=[d]);workspace.currentDesktop=d;');time.sleep(1)
 check('recreated desktop receives configured Dwindle',window(B)['geometry']!=window(C)['geometry'])
 (EVIDENCE/'tested.json').write_text(json.dumps(state(),indent=2))
finally:
 if pad_sent:
  # Remove only our own pad entry before closing; desktop change closes overlays.
  action('ScratchpadToggle');focus(A);action('ScratchpadSend')
 for p in apps:
  if p.poll() is None:p.terminate();p.wait(5)
 # Restore settings before removing test surfaces; don't unload Krohnkite.
 for (g,k),v in saved.items():
  if g!='Script-ashlar-dynamic-desktops':write(g,k,v)
 reconfigure()
 js('workspace.currentDesktop=workspace.desktops.filter(d=>d.id==='+json.dumps(initial['desktop'])+')[0];workspace.desktops.slice().filter(d=>d.name.indexOf('+json.dumps(TAG)+')===0).forEach(d=>workspace.removeDesktop(d));var w=workspace.windowList().filter(w=>String(w.internalId)==='+json.dumps(initial['active'])+')[0];if(w&&!w.minimized&&!w.skipPager)workspace.activeWindow=w;')
 write('Script-ashlar-dynamic-desktops','Dynamic',saved[('Script-ashlar-dynamic-desktops','Dynamic')]);time.sleep(.5)
 # Stock reconfigure can alter a minimized client's deferred frame height.
 # Restore only original minimized windows, without unminimizing/focusing them.
 js('var saved='+json.dumps(initial['windows'])+';workspace.windowList().forEach(w=>{var old=saved.filter(o=>o.id===String(w.internalId))[0];if(old&&old.min&&w.minimized)w.frameGeometry=old.geometry;});')
 time.sleep(.7)
 final=state();(EVIDENCE/'final.json').write_text(json.dumps(final,indent=2))
 check('original desktop and IDs restored',final['desktop']==initial['desktop'] and final['desktops']==initial['desktops'])
 cfg=parse();check('managed config values restored exactly',all(cfg.get(g,k,fallback=None)==v for (g,k),v in saved.items()))
 oldwins={w['id']:w for w in initial['windows']};newwins={w['id']:w for w in final['windows']}
 changes={i:{k:(w[k],newwins.get(i,{}).get(k)) for k in ('min','pager','switcher','above','all','desktops','geometry') if w[k]!=newwins.get(i,{}).get(k)} for i,w in oldwins.items()}
 changes={i:v for i,v in changes.items() if v};(EVIDENCE/'user-window-diff.json').write_text(json.dumps(changes,indent=2))
 check('user windows flags/desktops/geometries unchanged',not changes,changes)
 print('EVIDENCE '+str(EVIDENCE),flush=True)
