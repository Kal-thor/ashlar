#!/usr/bin/env python3
"""Opt-in real Global Theme test; restore desktop in finally. No KWin restart.
Writes evidence to $THEME_LIVE_EVIDENCE (a new, empty directory); changes only border colour keys when
restoring kwinrc, so concurrent Zen/gap edits are not rolled back.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('extras', HERE/'theme-extras.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
OUT = Path(os.environ['THEME_LIVE_EVIDENCE'])  # a new, empty evidence directory
if subprocess.check_output(['qdbus6', 'org.freedesktop.ScreenSaver', '/ScreenSaver',
                            'org.freedesktop.ScreenSaver.GetActive'], text=True).strip() != 'false':
    raise SystemExit('BLOCKED: screen locked; no theme switches')
if OUT.exists():
    raise SystemExit('Evidence exists; move it before rerunning (never overwrite originals).')
OUT.mkdir()
log=[]
def say(text):
    print(text, flush=True); log.append(text)
    (OUT/'results.txt').write_text('\n'.join(log)+'\n')
def run(*a): return subprocess.check_output(a,text=True,stderr=subprocess.STDOUT,timeout=60).strip()
def shell(js):return run('qdbus6','org.kde.plasmashell','/PlasmaShell','org.kde.PlasmaShell.evaluateScript',js)
def wallpaper():
    return json.loads(shell('var out=[]; var ds=desktops(); for(var i=0;i<ds.length;i++){var d=ds[i]; d.currentConfigGroup=["Wallpaper","org.kde.image","General"]; out.push({id:d.id,plugin:d.wallpaperPlugin,image:d.readConfig("Image")});} print(JSON.stringify(out));'))
def restore_wallpaper(items):
    shell('var old='+json.dumps(items)+'; var ds=desktops(); for(var i=0;i<ds.length;i++) {for(var j=0;j<old.length;j++) {if(ds[i].id==old[j].id){ds[i].wallpaperPlugin=old[j].plugin;ds[i].currentConfigGroup=["Wallpaper","org.kde.image","General"];ds[i].writeConfig("Image",old[j].image);}}}')
def wait_done(pkg):
    for _ in range(100):
        if m.read_last()==pkg and run('systemctl','--user','show','ashlar-theme-extras.service','-p','ActiveState','--value')=='inactive': return
        time.sleep(.1)
    raise AssertionError('watcher did not finish: '+pkg)

original=m.current_package(); wallpapers=wallpaper()
(OUT/'original.json').write_text(json.dumps({'package':original,'wallpapers':wallpapers},indent=2))
files=['kdeglobals','konsolerc','katerc','kwriterc','kscreenlockerrc','plasmarc','ksplashrc','kcminputrc']
snap={}
for name in files:
    p=m.CONFIG/name; snap[str(p)]=p.read_bytes() if p.exists() else None
    if p.exists(): shutil.copy2(p,OUT/name)
# Save kdedefaults exactly, including package/splash.
defdir=m.CONFIG/'kdedefaults'; shutil.copytree(defdir,OUT/'kdedefaults')
# Only colours + decoration settings touched by KDE. Do not restore Zen keys.
keys=[('kwinrc',[m.RC],k) for k in m.BORDER_KEYS]
keys += [('ashlarrc',['General'],'BorderPreset')]
keys += [('kwinrc',['org.kde.kdecoration2'],k) for k in ['library','theme','NoPlugin']]
oldkeys=[(f,g,k,m.raw_read(f,g,k)) for f,g,k in keys]
(OUT/'keys.json').write_text(json.dumps(oldkeys,indent=2))
for p in [m.LAST,m.ORIGINAL,m.profile_path()]:
    snap[str(p)]=p.read_bytes() if p.exists() else None
(OUT/'snap.json').write_text(json.dumps({p:(b.hex() if b is not None else None) for p,b in snap.items()}))
say('ORIGINAL '+original+' '+json.dumps(wallpapers))
try:
    for pkg in [m.PREFIX+x for x in ('mistwood','eclipse','beast','ember')]+['org.kde.breezedark.desktop','org.kde.breeze.desktop']:
        beforewall=wallpaper()
        run('plasma-apply-lookandfeel','-a',pkg)
        wait_done(pkg)
        plan=m.plan_for(pkg)
        for k,v in plan['border']['kwinrc'].items():
            assert m.raw_read('kwinrc',[m.RC],k)==v,(pkg,k,v,m.raw_read('kwinrc',[m.RC],k))
        assert m.raw_read('konsolerc',['Desktop Entry'],'DefaultProfile')=='Global Theme.profile'
        assert m.raw_read(str(m.profile_path()),['Appearance'],'ColorScheme')==plan['konsole']
        for rc in ('katerc','kwriterc'):
            assert m.raw_read(rc,['KTextEditor Renderer'],'Color Theme')==plan['editor']
            assert m.raw_read(rc,['KTextEditor Renderer'],'Auto Color Theme Selection')=='false'
        if plan['wallpaper']:
            assert all(x['image'].removeprefix('file://')==plan['wallpaper'] for x in wallpaper())
        else:
            assert wallpaper()==beforewall,'stock wallpaper was changed by bridge'
        assert run('kreadconfig6','--file','ksplashrc','--group','KSplash','--key','Theme')=='org.kde.breeze.desktop'
        (OUT/(pkg+'.json')).write_text(json.dumps({'plan':plan,'wallpaper':wallpaper()},indent=2))
        say('PASS '+pkg+' border='+str(plan['border']['kwinrc'].get('OutlineColor','palette Highlight/Mid'))+' Konsole='+plan['konsole']+' editor='+plan['editor']+' wallpaper='+json.dumps(wallpaper()))
    # User overrides survive unrelated kdeglobals writes and login/oneshot runs.
    m.kwrite('katerc',['KTextEditor Renderer'],'Color Theme','Nord')
    stamp=m.LAST.read_bytes()
    m.kwrite('kdeglobals',['ThemeExtrasTest'],'Probe','1')
    time.sleep(1)
    run('systemctl','--user','start','ashlar-theme-extras.service')
    assert m.raw_read('katerc',['KTextEditor Renderer'],'Color Theme')=='Nord'
    assert m.LAST.read_bytes()==stamp
    say('PASS same-ID unrelated kdeglobals write + service start preserves manual editor override')
    assert m.reset()
    time.sleep(1)
    assert m.current_package()==original
    assert wallpaper()==wallpapers
    for f,g,k,v in oldkeys:
        if g == [m.RC] or f == 'ashlarrc': assert m.raw_read(f,g,k)==v,(f,g,k)
    say('PASS real reset: original theme, wallpaper and every border colour/palette key restored (including absent keys)')
finally:
    run('systemctl','--user','stop','ashlar-theme-extras.path')
    run('systemctl','--user','stop','ashlar-theme-extras.service')
    run('plasma-apply-lookandfeel','-a',original)
    for p,b in snap.items():
        p=Path(p)
        if b is None: p.unlink(missing_ok=True)
        else: p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b)
    for p in defdir.iterdir():
        if p.is_file(): p.unlink()
    for p in (OUT/'kdedefaults').iterdir():shutil.copy2(p,defdir/p.name)
    for f,g,k,v in oldkeys:m.kwrite(f,g,k,v)
    restore_wallpaper(wallpapers)
    run('qdbus6','org.kde.KWin','/Effects','org.kde.kwin.Effects.reconfigureEffect','kwin4_effect_shapecorners')
    # Applying original restored live palette; restored raw files restore all overrides.
    run('systemctl','--user','start','ashlar-theme-extras.path')
    assert m.current_package()==original
    assert wallpaper()==wallpapers
    for f,g,k,v in oldkeys:assert m.raw_read(f,g,k)==v,(f,g,k)
    for p,b in snap.items():assert (Path(p).read_bytes() if Path(p).exists() else None)==b,p
    for p in (OUT/'kdedefaults').iterdir():assert (defdir/p.name).read_bytes()==p.read_bytes(),p.name
    say('RESTORE PASS: original Global Theme, live wallpaper(s), all saved raw config files, kdedefaults and border colour keys EXACT; Zen/gap/thickness keys left untouched')
    (OUT/'journal.txt').write_text(run('journalctl','--user','-u','ashlar-theme-extras.service','--since','10 minutes ago','--no-pager'))
