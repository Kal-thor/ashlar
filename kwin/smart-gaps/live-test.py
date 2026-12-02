#!/usr/bin/env python3
"""Real smart-gaps shortcut and Zen coexistence; own clients, exact cleanup."""
import ast
import os
from pathlib import Path
# Reuse the navigation harness's helpers without executing its test body.
source=Path(__file__).resolve().parents[1]/'jump-last-window/live-test.py'
tree=ast.parse(source.read_text(),str(source))
tree.body=tree.body[:next(i for i, node in enumerate(tree.body) if isinstance(node, ast.If))]
exec(compile(tree,str(source),'exec'))
import sys
sys.path.insert(0,str(ROOT/'tools'))
import ashlar_zen as zen
if cmd('qdbus6','org.freedesktop.ScreenSaver','/ScreenSaver','org.freedesktop.ScreenSaver.GetActive')=='true':raise SystemExit('BLOCKED: locked')
initial=state()
pads=[w for w in initial['windows'] if w['normal'] and w['pager'] and w['switcher']]
if any(any(p and p in w['cls'].lower() for p in os.environ.get('ASHLAR_TEST_PROTECT', '').lower().split(',')) or not w['min'] for w in pads):raise SystemExit('BLOCKED: pad occupied')
if zen.status()['active']:raise SystemExit('BLOCKED: Zen already active')
(EVIDENCE/'initial.json').write_text(json.dumps(initial,indent=2))
managed=[('Script-ashlar-dynamic-desktops','Dynamic'),('Script-krohnkite','soleWindowNoGaps'),('Script-ashlar-zen','Scope'),('Script-ashlar-zen','Gaps'),('Script-ashlar-zen','Gap')]
saved={(g,k):zen.read(g,k) for g,k in managed}
zen_before=zen.state_path().read_bytes() if zen.state_path().exists() else None
A=TAG+'-smart';B=TAG+'-second'
def helper(name):return cmd('busctl','--user','call','io.github.kal_thor.Ashlar.Helper','/','io.github.kal_thor.Ashlar.Helper',name)
try:
 write('Script-ashlar-dynamic-desktops','Dynamic','false')
 js('workspace.createDesktop(workspace.desktops.length,'+json.dumps(TAG)+');workspace.currentDesktop=workspace.desktops[workspace.desktops.length-1];')
 launch(A)
 write('Script-krohnkite','soleWindowNoGaps','false');reconfigure()
 normal=window(A)['geometry'];action('SmartGapsToggle')
 check('D-Bus shortcut enables stock smart gaps',zen.read(zen.TILER,'soleWindowNoGaps')=='true')
 smart=window(A)['geometry'];check('sole tile expands',smart['width']>normal['width'] and smart['height']>normal['height'],[normal,smart])
 second=launch(B);two=window(A)['geometry'];check('second tile restores normal outer gaps',two['x']>=normal['x'] and two['y']==normal['y'] and two['height']==normal['height'],two)
 second.terminate();second.wait(5);time.sleep(.8)
 for k,v in [('Scope','session'),('Gaps','true'),('Gap','0')]:write('Script-ashlar-zen',k,v)
 cmd('busctl','--user','call','io.github.kal_thor.Ashlar.Helper','/','io.github.kal_thor.Ashlar.Helper','ZenToggle','ss','','[]')
 time.sleep(1)
 st=zen.load();gaps=zen.read(zen.TILER,'gapsOverrideConfig');geometry=window(A)['geometry']
 action('SmartGapsToggle')
 check('toggle while Zen updates baseline',zen.read(zen.TILER,'soleWindowNoGaps')=='false')
 check('Zen saved originals are not corrupted',zen.load()==st)
 check('Zen gaps remain active',zen.read(zen.TILER,'gapsOverrideConfig')==gaps and window(A)['geometry']==geometry)
 helper('ZenOff');time.sleep(1)
 check('choice survives Zen off',zen.read(zen.TILER,'soleWindowNoGaps')=='false' and window(A)['geometry']==normal,window(A)['geometry'])
 action('SmartGapsToggle');check('normal toggle still works after Zen',window(A)['geometry']==smart)
 (EVIDENCE/'tested.json').write_text(json.dumps(state(),indent=2))
finally:
 zen.set_all(False)
 for p in apps:
  if p.poll() is None:p.terminate();p.wait(5)
 for (g,k),v in saved.items():
  if g!='Script-ashlar-dynamic-desktops':write(g,k,v)
 reconfigure()
 js('workspace.currentDesktop=workspace.desktops.filter(d=>d.id==='+json.dumps(initial['desktop'])+')[0];workspace.desktops.slice().filter(d=>d.name==='+json.dumps(TAG)+').forEach(d=>workspace.removeDesktop(d));var w=workspace.windowList().filter(w=>String(w.internalId)==='+json.dumps(initial['active'])+')[0];if(w&&!w.minimized&&!w.skipPager)workspace.activeWindow=w;')
 write('Script-ashlar-dynamic-desktops','Dynamic',saved[('Script-ashlar-dynamic-desktops','Dynamic')])
 js('var saved='+json.dumps(initial['windows'])+';workspace.windowList().forEach(w=>{var old=saved.filter(o=>o.id===String(w.internalId))[0];if(old&&old.min&&w.minimized)w.frameGeometry=old.geometry;});')
 time.sleep(.8)
 if zen_before is None:zen.state_path().unlink(missing_ok=True)
 else:zen.state_path().write_bytes(zen_before)
 final=state();(EVIDENCE/'final.json').write_text(json.dumps(final,indent=2))
 check('original desktop and IDs restored',final['desktop']==initial['desktop'] and final['desktops']==initial['desktops'])
 check('managed keys restored',all(zen.read(g,k)==v for (g,k),v in saved.items()))
 oldwins={w['id']:w for w in initial['windows']};newwins={w['id']:w for w in final['windows']}
 changes={i:{k:(w[k],newwins.get(i,{}).get(k)) for k in ('min','pager','switcher','above','all','desktops','geometry') if w[k]!=newwins.get(i,{}).get(k)} for i,w in oldwins.items()}
 changes={i:v for i,v in changes.items() if v}
 check('user windows unchanged',not changes,changes)
 print('EVIDENCE '+str(EVIDENCE))
