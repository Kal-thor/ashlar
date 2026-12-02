// Offline tests for kwin/fullscreen: node kwin/fullscreen-fill/test.cjs
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const MAIN=__dirname+'/contents/code/main.js';
function signal(){const f=[];const s=(...a)=>f.forEach(x=>x(...a));s.connect=x=>f.push(x);s.disconnect=x=>{const i=f.indexOf(x);if(i>=0)f.splice(i,1);};return s;}
const AREA={x:0,y:0,width:1920,height:1050};
function setup(){
  const timers=[],keys={},logs=[];
  const d1={id:'d1'},d2={id:'d2'},out={name:'eDP-1'};
  const ws={activeWindow:null,currentDesktop:d1,windows:[],windowRemoved:signal(),windowAdded:signal(),
    windowList(){return this.windows;},clientArea:(kind,w)=>Object.assign({},AREA)};
  const ctx={workspace:ws,readConfig:(k,d)=>d,print:(...a)=>logs.push(a.join(' ')),callDBus:()=>{},
    registerShortcut:(id,t,k,f)=>keys[id]={key:k,title:t,f},
    QTimer:function(){this.timeout={connect:f=>this.f=f};this.start=()=>timers.push(this.f);}};
  vm.runInNewContext(fs.existsSync(MAIN)?fs.readFileSync(MAIN,'utf8'):'',ctx);
  const t={ws,keys,logs,d1,d2,out,flush(){while(timers.length)timers.shift()();},
    win(extra={}){
      const w=Object.assign({normalWindow:true,dialog:false,utility:false,resourceClass:'test',caption:'Test',deleted:false,
        popupWindow:false,skipPager:false,skipSwitcher:false,keepAbove:false,keepBelow:true,onAllDesktops:false,
        fullScreen:false,fullScreenable:true,maximizable:true,resizeable:true,minimized:false,move:false,resize:false,
        desktops:[d1],output:out,_max:0,_restore:null,
        frameGeometry:{x:10,y:10,width:947,height:1030},
        maximizedChanged:signal(),fullScreenChanged:signal(),frameGeometryChanged:signal()},extra);
      Object.defineProperty(w,'maximizeMode',{get(){return w._max;}});
      // Model of KWin: maximize saves the restore geometry and fills the maximize area;
      // unmaximize puts the saved geometry back.
      w.setMaximize=function(v,h){const m=(v?1:0)|(h?2:0);if(m===w._max)return;
        if(m&&!w._max){w._restore=Object.assign({},w.frameGeometry);w._max=m;w.frameGeometry=Object.assign({},AREA);}
        else if(!m){w._max=0;w.frameGeometry=Object.assign({},w._restore);}
        w.maximizedChanged();};
      ws.windows.push(w);return w;}};
  return t;
}
const geo=w=>JSON.stringify(w.frameGeometry);
const R=(x,y,width,height)=>JSON.stringify({x,y,width,height});

// ---- Registration -----------------------------------------------------------
{
  const t=setup();
  assert.equal(t.keys.FullscreenToggle?.key,'Meta+Shift+F','FullscreenToggle on Meta+Shift+F');
  assert.equal(t.keys.FillToggle?.key,'Meta+F','FillToggle on Meta+F');
  console.log('PASS registration: Meta+F fill, Meta+Shift+F fullscreen');
}
// ---- Real fullscreen --------------------------------------------------------
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FullscreenToggle.f();assert.equal(w.fullScreen,true);
  t.keys.FullscreenToggle.f();assert.equal(w.fullScreen,false);
  console.log('PASS fullscreen: toggles real fullscreen on the focused window');
}
for(const [name,props] of [['pad',{keepAbove:true,skipSwitcher:true,skipPager:true,keepBelow:false}],
    ['not fullscreenable',{fullScreenable:false}],['shell',{normalWindow:false}],['popup',{popupWindow:true}],
    ['minimized',{minimized:true}],['deleted',{deleted:true}]]){
  const t=setup(),w=t.win(props);t.ws.activeWindow=w;
  t.keys.FullscreenToggle.f();assert.equal(w.fullScreen,false,name+' must be left alone');
}
{const t=setup();t.keys.FullscreenToggle.f();t.keys.FillToggle.f();t.flush();}
console.log('PASS fullscreen: pads, shell, popups, minimized, non-fullscreenable and no window are no-ops');
{
  const t=setup(),w=t.win({keepBelow:false,keepAbove:true,skipPager:true,onAllDesktops:true});t.ws.activeWindow=w;
  t.keys.FullscreenToggle.f();assert.equal(w.fullScreen,true,'a pinned window may go fullscreen');
  assert.equal(w.keepAbove,true);assert.equal(w.onAllDesktops,true);assert.equal(w.skipPager,true);
  console.log('PASS fullscreen: a pinned window goes fullscreen and keeps its pin flags');
}

// ---- Fill (Hyprland fullscreen 1) -------------------------------------------
{
  // Two tiles with 10 px outer gaps: fill = their union = work area minus gaps.
  const t=setup(),a=t.win(),b=t.win({frameGeometry:{x:962,y:10,width:948,height:1030}});t.ws.activeWindow=b;
  t.keys.FillToggle.f();t.flush();
  assert.equal(b.maximizeMode,3,'filled window is natively maximized, so Krohnkite keeps its tile slot');
  assert.equal(geo(b),R(10,10,1900,1030));
  assert.equal(geo(a),R(10,10,947,1030),'other tiles untouched');
  t.keys.FillToggle.f();t.flush();
  assert.equal(b.maximizeMode,0);assert.equal(geo(b),R(962,10,948,1030));
  console.log('PASS fill: work area minus the current outer gaps, exact tile restored on toggle');
}
{
  const t=setup(),w=t.win({frameGeometry:{x:0,y:0,width:1920,height:1050}});t.ws.activeWindow=w;   // smart gaps sole tile
  t.keys.FillToggle.f();t.flush();assert.equal(geo(w),R(0,0,1920,1050));
  console.log('PASS fill: a smart-gaps sole tile fills the whole work area');
}
{
  // Tiles elsewhere (other desktop, other output, minimized, pads, floating) do not count.
  const t=setup(),w=t.win({frameGeometry:{x:500,y:300,width:700,height:400}});
  t.win({desktops:[t.d2],frameGeometry:{x:0,y:0,width:1920,height:1050}});
  t.win({output:{name:'HDMI'},frameGeometry:{x:0,y:0,width:1920,height:1050}});
  t.win({minimized:true,frameGeometry:{x:0,y:0,width:1920,height:1050}});
  t.win({keepBelow:false,frameGeometry:{x:0,y:0,width:1920,height:1050}});
  t.ws.activeWindow=w;t.keys.FillToggle.f();t.flush();
  assert.equal(geo(w),R(500,300,700,400),'only its own tile counts');
  console.log('PASS fill: only tiles on the current desktop and output define the gaps');
}
{
  const t=setup(),f=t.win({keepBelow:false,frameGeometry:{x:300,y:200,width:600,height:400}});
  t.win();t.win({frameGeometry:{x:962,y:10,width:948,height:1030}});t.ws.activeWindow=f;
  t.keys.FillToggle.f();t.flush();assert.equal(geo(f),R(10,10,1900,1030),'floating window fills the tiled area');
  assert.equal(f.keepBelow,false);assert.equal(f.keepAbove,false);
  t.keys.FillToggle.f();t.flush();assert.equal(geo(f),R(300,200,600,400),'floating geometry restored');
  const u=setup(),g=u.win({keepBelow:false,frameGeometry:{x:300,y:200,width:600,height:400}});u.ws.activeWindow=g;
  u.keys.FillToggle.f();u.flush();assert.equal(geo(g),R(0,0,1920,1050),'no tiles: the work area');
  console.log('PASS fill: floating windows fill the tiled area (work area when no tiles) and get their geometry back');
}
for(const [name,props] of [['pad',{keepAbove:true,skipSwitcher:true,skipPager:true,keepBelow:false}],
    ['PiP',{caption:'Picture-in-Picture',keepBelow:false}],['not maximizable',{maximizable:false}],
    ['shell',{normalWindow:false}],['minimized',{minimized:true}]]){
  const t=setup(),w=t.win(props);t.ws.activeWindow=w;const before=geo(w);
  t.keys.FillToggle.f();t.flush();assert.equal(geo(w),before,name+' must be left alone');assert.equal(w.maximizeMode,0);
}
console.log('PASS fill: pads, PiP, shell, minimized and non-maximizable windows are no-ops');
{
  // KWin re-fits a maximized window to the full maximize area when the work area changes.
  const t=setup(),w=t.win();t.win({frameGeometry:{x:962,y:10,width:948,height:1030}});t.ws.activeWindow=w;
  t.keys.FillToggle.f();t.flush();
  w.frameGeometry=Object.assign({},AREA);w.frameGeometryChanged();t.flush();
  assert.equal(geo(w),R(10,10,1900,1030),'fill re-applied after a re-fit');
  w.resize=true;w.frameGeometry={x:10,y:10,width:800,height:600};w.frameGeometryChanged();t.flush();
  assert.equal(geo(w),R(10,10,800,600),'interactive resize is never fought');
  console.log('PASS fill: re-applied after KWin re-fits it, never fights an interactive resize');
}
{
  const t=setup(),w=t.win();t.win({frameGeometry:{x:962,y:10,width:948,height:1030}});t.ws.activeWindow=w;
  t.keys.FillToggle.f();t.flush();
  w.setMaximize(false,false);t.flush();               // e.g. Meta+Shift+M
  assert.equal(geo(w),R(10,10,947,1030));
  t.keys.FillToggle.f();t.flush();assert.equal(geo(w),R(10,10,1900,1030),'unmaximized elsewhere: next press fills again');
  console.log('PASS fill: forgets a window unmaximized by other means');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FillToggle.f();t.flush();w.deleted=true;t.ws.windowRemoved(w);t.flush();
  const v=t.win();t.ws.activeWindow=v;t.keys.FillToggle.f();t.flush();assert.equal(v.maximizeMode,3);
  console.log('PASS fill: a closed window is forgotten');
}
{
  // Fill on a fullscreen window leaves fullscreen and fills; fullscreen on a filled window and back keeps the fill.
  const t=setup(),w=t.win();t.win({frameGeometry:{x:962,y:10,width:948,height:1030}});t.ws.activeWindow=w;
  w.fullScreen=true;t.keys.FillToggle.f();t.flush();
  assert.equal(w.fullScreen,false);assert.equal(w.maximizeMode,3);assert.equal(geo(w),R(10,10,1900,1030));
  t.keys.FullscreenToggle.f();assert.equal(w.fullScreen,true);t.keys.FullscreenToggle.f();
  assert.equal(w.maximizeMode,3,'still filled after leaving fullscreen');
  t.keys.FillToggle.f();t.flush();assert.equal(w.maximizeMode,0);assert.equal(geo(w),R(10,10,947,1030));
  console.log('PASS fill/fullscreen: switching between the modes keeps the tile to restore');
}
{
  // A natively maximized window (Meta+Shift+M) is converted to fill; the next press restores it.
  const t=setup(),w=t.win(),o=t.win({frameGeometry:{x:962,y:10,width:948,height:1030}});t.ws.activeWindow=w;
  w.setMaximize(true,true);o.frameGeometry={x:10,y:10,width:1900,height:1030};  // Krohnkite gives the sibling the area
  t.keys.FillToggle.f();t.flush();assert.equal(geo(w),R(10,10,1900,1030));
  t.keys.FillToggle.f();t.flush();assert.equal(w.maximizeMode,0);assert.equal(geo(w),R(10,10,947,1030));
  console.log('PASS fill: a maximized window gets gaps, then its tile back');
}
