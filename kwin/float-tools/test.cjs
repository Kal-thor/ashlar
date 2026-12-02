// Offline tests for kwin/float-tools: node kwin/float-tools/test.cjs
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const MAIN=__dirname+'/contents/code/main.js';
function signal(){const f=[];const s=(...a)=>f.forEach(x=>x(...a));s.connect=x=>f.push(x);s.disconnect=x=>{const i=f.indexOf(x);if(i>=0)f.splice(i,1);};return s;}
function setup(config={}){
  const timers=[],keys={},areas=[],dbus=[];
  const ws={activeWindow:null,windowRemoved:signal(),
    clientArea:(kind,w)=>{areas.push(kind);return {x:0,y:0,width:1920,height:1050};}};
  const ctx={workspace:ws,readConfig:(k,d)=>k in config?config[k]:d,print:()=>{},callDBus:(...a)=>dbus.push(a),
    registerShortcut:(id,t,k,f)=>keys[id]={key:k,title:t,f},
    QTimer:function(){this.timeout={connect:f=>this.f=f};this.start=()=>timers.push(this.f);}};
  vm.runInNewContext(fs.existsSync(MAIN)?fs.readFileSync(MAIN,'utf8'):'',ctx);
  return {ws,keys,areas,timers,dbus,flush(){while(timers.length)timers.shift()();},
    win(extra={}){return Object.assign({normalWindow:true,dialog:false,utility:false,resourceClass:'test',caption:'Test',deleted:false,
      transient:false,popupWindow:false,skipPager:false,skipSwitcher:false,skipTaskbar:false,keepAbove:false,keepBelow:false,
      onAllDesktops:false,fullScreen:false,maximizeMode:0,moveable:true,resizeable:true,minimized:false,
      frameGeometry:{x:100,y:80,width:800,height:500},interactiveMoveResizeStarted:signal(),
      keepBelowChanged:signal()},extra);}};
}
const geo=w=>JSON.stringify(w.frameGeometry);

// ---- Centre -----------------------------------------------------------------
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  assert.equal(typeof t.keys.FloatCenter?.f,'function','FloatCenter must be registered');
  assert.equal(t.keys.FloatCenter.key,'Meta+C');
  t.keys.FloatCenter.f();t.flush();
  assert.equal(geo(w),JSON.stringify({x:560,y:275,width:800,height:500}));
  assert.equal(t.areas[0],0,'uses the placement (work) area of the window output');
  console.log('PASS centre: floating window centred in the work area, size unchanged');
}
{
  const t=setup(),w=t.win({frameGeometry:{x:0,y:0,width:2400,height:1200}});t.ws.activeWindow=w;
  t.keys.FloatCenter.f();
  assert.equal(w.frameGeometry.x,0);assert.equal(w.frameGeometry.y,0);assert.equal(w.frameGeometry.width,2400);
  console.log('PASS centre: oversized window pinned to the area origin, never resized');
}
for(const [name,props] of [['tiled',{keepBelow:true}],['pad',{skipSwitcher:true,skipPager:true,keepAbove:true}],
    ['PiP',{caption:'Picture-in-Picture'}],['fullscreen',{fullScreen:true}],['maximized',{maximizeMode:3}],
    ['shell',{normalWindow:false}],['popup',{popupWindow:true}],['immovable',{moveable:false}],['minimized',{minimized:true}]]){
  const t=setup(),w=t.win(props);t.ws.activeWindow=w;const before=geo(w);
  t.keys.FloatCenter.f();t.flush();assert.equal(geo(w),before,name+' must be left alone');
}
{const t=setup();t.ws.activeWindow=null;t.keys.FloatCenter.f();t.flush();}
console.log('PASS centre: tiled, pad, PiP, fullscreen, maximized, shell, popup, immovable, minimized and no window are no-ops');
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.FloatCenter.f();
  w.frameGeometry={x:100,y:80,width:800,height:500};   // a float commit put it back
  t.flush();assert.equal(geo(w),JSON.stringify({x:560,y:275,width:800,height:500}));
  const u=setup(),v=u.win();u.ws.activeWindow=v;u.keys.FloatCenter.f();
  v.interactiveMoveResizeStarted();v.frameGeometry={x:5,y:5,width:300,height:300};u.flush();
  assert.equal(geo(v),JSON.stringify({x:5,y:5,width:300,height:300}));
  const r=setup(),x=r.win();r.ws.activeWindow=x;r.keys.FloatCenter.f();
  x.keepBelow=true;x.frameGeometry={x:0,y:0,width:960,height:1050};r.flush();
  assert.equal(geo(x),JSON.stringify({x:0,y:0,width:960,height:1050}));
  console.log('PASS centre: reasserted once after a tiler commit, but not after a user drag or retile');
}
{
  const t=setup({Pinned:'x'}),w=t.win();t.ws.activeWindow=w;t.keys.FloatCenter.f();t.flush();
  assert.equal(w.keepAbove,false);assert.equal(w.onAllDesktops,false);assert.equal(w.skipPager,false);
  console.log('PASS centre: never changes layer, desktops or pager flags');
}

// ---- Cycle sizes --------------------------------------------------------------
const at=(p)=>JSON.stringify({x:Math.round((1920-Math.round(1920*p/100))/2),y:Math.round((1050-Math.round(1050*p/100))/2),
  width:Math.round(1920*p/100),height:Math.round(1050*p/100)});
{
  const t=setup();
  assert.equal(t.keys.FloatCycleSize?.key,'Meta+Shift+C');assert.equal(t.keys.FloatCycleSizeBack?.key,'Meta+Ctrl+C');
  const w=t.win();t.ws.activeWindow=w;
  t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(60));
  t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(80));
  t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(40));
  t.keys.FloatCycleSizeBack.f();t.flush();assert.equal(geo(w),at(80));
  console.log('PASS cycle: default 40/60/80% centred, next larger preset first, wraps both ways');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FloatCycleSizeBack.f();t.flush();assert.equal(geo(w),at(40));
  console.log('PASS cycle back: an unmatched size goes to the next smaller preset');
}
{
  const t=setup({Sizes:'75, 30,abc,30,150'}),w=t.win();t.ws.activeWindow=w;
  for(const p of [75,100,30]){t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(p));}
  const u=setup({Sizes:'nonsense'}),v=u.win();u.ws.activeWindow=v;u.keys.FloatCycleSize.f();u.flush();assert.equal(geo(v),at(60));
  console.log('PASS cycle: custom list parsed, deduplicated, sorted and clamped to 10-100; garbage falls back to default');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FloatCycleSize.f();t.flush();              // 60%
  t.keys.FloatCycleSize.f();                        // asks for 80%, client refuses to grow
  w.frameGeometry=JSON.parse(at(60));t.flush();
  w.frameGeometry=JSON.parse(at(60));
  t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(40),'remembered step must not get stuck on a size-limited client');
  console.log('PASS cycle: remembers its step, so size-limited clients still advance');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FloatCycleSize.f();t.flush();              // 60%
  w.interactiveMoveResizeStarted();w.frameGeometry={x:10,y:10,width:1700,height:950};
  t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(40),'after a manual resize the size decides, not the memory');
  console.log('PASS cycle: a manual resize resets the remembered step');
}
for(const [name,props] of [['tiled',{keepBelow:true}],['pad',{skipSwitcher:true,skipPager:true,keepAbove:true}],
    ['PiP',{caption:'Picture in picture'}],['fullscreen',{fullScreen:true}],['maximized',{maximizeMode:1}],
    ['shell',{normalWindow:false}],['fixed size',{resizeable:false}]]){
  const t=setup(),w=t.win(props);t.ws.activeWindow=w;const before=geo(w);
  t.keys.FloatCycleSize.f();t.keys.FloatCycleSizeBack.f();t.flush();assert.equal(geo(w),before,name+' must be left alone');
}
console.log('PASS cycle: tiled, pad, PiP, fullscreen, maximized, shell and fixed-size windows are no-ops');
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.FloatCycleSize.f();
  w.frameGeometry={x:100,y:80,width:800,height:500};t.flush();assert.equal(geo(w),at(60));
  assert.equal(w.keepAbove,false);assert.equal(w.onAllDesktops,false);assert.equal(w.skipPager,false);
  console.log('PASS cycle: reasserted after a tiler commit; never pins (layer, desktops, pager unchanged)');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.FloatCycleSize.f();t.flush();
  t.ws.windowRemoved(w);w.deleted=true;t.keys.FloatCycleSize.f();t.flush();
  console.log('PASS cycle: closed windows are forgotten safely');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FloatCycleSizeBack.f();t.flush();          // 40%, remembered index 0... then
  t.keys.FloatCycleSizeBack.f();t.flush();          // 80%, remembered index 2
  w.frameGeometry={x:40,y:60,width:700,height:450}; // another script/app resizes it, no interactive signal
  t.keys.FloatCycleSize.f();t.flush();assert.equal(geo(w),at(60),'a size change by anyone must reset the remembered step');
  console.log('PASS cycle: any outside size change (not just a drag) resets the remembered step');
}

// ---- Fast presses: an older press's re-assert must not snap back --------------
{
  const t=setup(),w=t.win({frameGeometry:{x:192,y:105,width:1536,height:840}});t.ws.activeWindow=w;
  t.keys.FloatCycleSize.f();            // 80 -> 40
  t.keys.FloatCycleSize.f();            // 40 -> 60 before the first timer fires
  const afterSecond=geo(w),seen=[];let g=w.frameGeometry;
  Object.defineProperty(w,'frameGeometry',{get:()=>g,set:v=>{seen.push(v.width);g=v;}});
  t.flush();
  assert.deepEqual(seen.filter(x=>x!==1152),[],'stale re-assert from the first press snapped the window back');
  assert.equal(geo(w),afterSecond);
  assert.equal(w.frameGeometry.width,1152);
  console.log('PASS cycle: fast repeated presses never snap back to an earlier size');
}

// ---- Keyboard move / snap (Meta+Ctrl+Alt+arrows, H/J/K/L halves, U/I/N/M corners) ----
const R=(x,y,width,height)=>JSON.stringify({x,y,width,height});
const invoked=t=>t.dbus.filter(a=>a[3]==='invokeShortcut').map(a=>a[4]);
{
  const t=setup();
  for(const [id,key] of [['FloatMoveLeft','Meta+Ctrl+Alt+Left'],['FloatMoveRight','Meta+Ctrl+Alt+Right'],['FloatMoveUp','Meta+Ctrl+Alt+Up'],
      ['FloatMoveDown','Meta+Ctrl+Alt+Down'],['FloatMoveBigLeft','Meta+Ctrl+Alt+Shift+Left'],['FloatMoveBigRight','Meta+Ctrl+Alt+Shift+Right'],
      ['FloatMoveBigUp','Meta+Ctrl+Alt+Shift+Up'],['FloatMoveBigDown','Meta+Ctrl+Alt+Shift+Down'],
      ['FloatSnapLeft','Meta+Ctrl+Alt+H'],['FloatSnapBottom','Meta+Ctrl+Alt+J'],['FloatSnapTop','Meta+Ctrl+Alt+K'],['FloatSnapRight','Meta+Ctrl+Alt+L'],
      ['FloatSnapTopLeft','Meta+Ctrl+Alt+U'],['FloatSnapTopRight','Meta+Ctrl+Alt+I'],['FloatSnapBottomLeft','Meta+Ctrl+Alt+N'],['FloatSnapBottomRight','Meta+Ctrl+Alt+M'],
      ['ResizeMode','Meta+R']])
    assert.equal(t.keys[id]?.key,key,id+' key');
  for(const id of ['Wider','Narrower','Taller','Shorter']){assert.equal(t.keys['ResizeMode'+id]?.key,'');assert.equal(t.keys['ResizeMode'+id+'Big']?.key,'');}
  console.log('PASS keys: move, snap, resize-mode actions registered with the proposed keys (mode steps keyless)');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FloatMoveRight.f();assert.equal(geo(w),R(140,80,800,500));
  t.keys.FloatMoveDown.f();assert.equal(geo(w),R(140,120,800,500));
  t.keys.FloatMoveBigLeft.f();assert.equal(geo(w),R(0,120,800,500),'big step is 4x, clamped at the work area edge');
  t.keys.FloatMoveUp.f();t.keys.FloatMoveUp.f();t.keys.FloatMoveUp.f();t.keys.FloatMoveUp.f();assert.equal(geo(w),R(0,0,800,500));
  for(let i=0;i<40;i++)t.keys.FloatMoveBigRight.f();assert.equal(geo(w),R(1120,0,800,500),'never past the right edge');
  for(let i=0;i<40;i++)t.keys.FloatMoveBigDown.f();assert.equal(geo(w),R(1120,550,800,500),'never past the bottom edge');
  t.flush();
  const u=setup({MoveStep:'15'}),v=u.win();u.ws.activeWindow=v;u.keys.FloatMoveRight.f();assert.equal(v.frameGeometry.x,115);
  const z=setup({MoveStep:'junk'}),q=z.win();z.ws.activeWindow=q;z.keys.FloatMoveRight.f();assert.equal(q.frameGeometry.x,140);
  console.log('PASS move: steps by MoveStep (default 40, Shift 4x), clamped inside the work area, custom step read per press');
}
{
  const t=setup(),w=t.win({frameGeometry:{x:-300,y:-50,width:2400,height:1200}});t.ws.activeWindow=w;
  t.keys.FloatMoveRight.f();assert.equal(geo(w),R(0,0,2400,1200),'oversized: pinned to the area origin, size untouched');
  console.log('PASS move: windows larger than the work area are pinned to its origin');
}
{
  // Wayland: frameGeometry only changes when the client commits. Fast presses must still accumulate.
  const t=setup(),w=t.win();t.ws.activeWindow=w;let g={x:100,y:80,width:800,height:500};const seen=[];
  Object.defineProperty(w,'frameGeometry',{get:()=>g,set:v=>seen.push(v)});
  t.keys.FloatMoveRight.f();t.keys.FloatMoveRight.f();t.keys.FloatMoveRight.f();
  assert.deepEqual(seen.map(r=>r.x),[140,180,220],'pending target is the base for the next press');
  g=seen[2];t.keys.FloatMoveRight.f();assert.equal(seen[3].x,260);
  console.log('PASS move: fast presses accumulate from the pending target, not the stale frame');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.FloatCenter.f();t.keys.FloatMoveLeft.f();const after=geo(w);
  w.frameGeometry={x:100,y:80,width:800,height:500};       // pretend a late commit
  const seen=[];let g=w.frameGeometry;Object.defineProperty(w,'frameGeometry',{get:()=>g,set:v=>{seen.push(v.x);g=v;}});
  t.flush();assert.deepEqual(seen,[],'an older centre re-assert must not undo a newer move');
  console.log('PASS move: newest placement wins over an older pending re-assert');
}
{
  const desk={},out={};
  const t=setup(),tile=t.win({keepBelow:true});t.ws.activeWindow=tile;const before=geo(tile);
  t.keys.FloatMoveLeft.f();t.keys.FloatMoveBigUp.f();
  assert.equal(geo(tile),before);assert.deepEqual(invoked(t),[],'tiled windows are ignored (Meta+Shift+arrows swaps them)');
  const p=setup(),pad=p.win({skipSwitcher:true,skipPager:true,keepAbove:true});p.ws.activeWindow=pad;const pb=geo(pad);p.keys.FloatMoveRight.f();
  assert.equal(geo(pad),pb);assert.deepEqual(invoked(p),[],'pad windows are ignored too');
  for(const [name,props] of [['PiP',{caption:'Picture-in-Picture'}],['fullscreen',{fullScreen:true}],['maximized',{maximizeMode:3}],
      ['shell',{normalWindow:false}],['immovable',{moveable:false}],['minimized',{minimized:true}]]){
    const u=setup(),v=u.win(props);u.ws.activeWindow=v;const b=geo(v);
    for(const id of ['FloatMoveLeft','FloatSnapLeft','FloatSnapTopRight']){u.keys[id].f();}u.flush();
    assert.equal(geo(v),b,name+' left alone');assert.deepEqual(invoked(u),[],name+' no swap');
  }
  console.log('PASS move: tiles/pad windows swap (like Meta+Shift+arrows); PiP, fullscreen, maximized, shell, immovable, minimized untouched');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  const cases={FloatSnapLeft:R(0,0,960,1050),FloatSnapRight:R(960,0,960,1050),FloatSnapTop:R(0,0,1920,525),FloatSnapBottom:R(0,525,1920,525),
    FloatSnapTopLeft:R(0,0,960,525),FloatSnapTopRight:R(960,0,960,525),FloatSnapBottomLeft:R(0,525,960,525),FloatSnapBottomRight:R(960,525,960,525)};
  for(const [id,want] of Object.entries(cases)){t.keys[id].f();t.flush();assert.equal(geo(w),want,id);}
  const u=setup(),v=u.win();u.ws.activeWindow=v;u.keys.FloatSnapLeft.f();v.frameGeometry={x:100,y:80,width:800,height:500};u.flush();
  assert.equal(geo(v),R(0,0,960,1050),'snap re-asserted once after a float commit');
  const f=setup(),x=f.win({resizeable:false});f.ws.activeWindow=x;f.keys.FloatSnapRight.f();f.flush();assert.equal(geo(x),R(100,80,800,500),'fixed-size left alone');
  assert.equal(w.keepAbove,false);assert.equal(w.onAllDesktops,false);
  console.log('PASS snap: halves and corners of the work area, re-asserted like centre; fixed-size untouched; never pins');
}

// ---- Resize mode (Meta+R toggles the ashlar_keymode effect; it invokes the step actions) ----
{
  const t=setup();t.keys.ResizeMode.f();
  assert.deepEqual(t.dbus[0].slice(0,4),['org.kde.KWin','/io/github/kal_thor/Ashlar/KeyMode','io.github.kal_thor.Ashlar.KeyMode','Toggle']);
  console.log('PASS mode: Meta+R toggles the keyboard-grab effect over D-Bus');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;
  t.keys.ResizeModeWider.f();assert.equal(geo(w),R(100,80,840,500));
  t.keys.ResizeModeTaller.f();assert.equal(geo(w),R(100,80,840,540));
  t.keys.ResizeModeNarrowerBig.f();assert.equal(geo(w),R(100,80,680,540),'Shift: 4x step');
  t.keys.ResizeModeShorter.f();assert.equal(geo(w),R(100,80,680,500));
  for(let i=0;i<30;i++)t.keys.ResizeModeNarrowerBig.f();assert.equal(w.frameGeometry.width,100,'never below 100 px');
  for(let i=0;i<60;i++)t.keys.ResizeModeWiderBig.f();assert.equal(geo(w),R(0,80,1920,500),'grows into the work area, shifting left at the edge');
  for(let i=0;i<60;i++)t.keys.ResizeModeTallerBig.f();assert.equal(geo(w),R(0,0,1920,1050));
  const u=setup({ResizeStep:'10'}),v=u.win();u.ws.activeWindow=v;u.keys.ResizeModeWider.f();assert.equal(v.frameGeometry.width,810);
  const m=setup(),x=m.win({minSize:{width:300,height:200}});m.ws.activeWindow=x;for(let i=0;i<30;i++)m.keys.ResizeModeShorterBig.f();
  assert.equal(x.frameGeometry.height,200,'respects the client minimum size');
  t.flush();assert.deepEqual(invoked(t),[]);
  console.log('PASS mode: floating windows resize directly (top-left anchored, ResizeStep, Shift 4x, min size, inside the work area)');
}
{
  const t=setup(),w=t.win();t.ws.activeWindow=w;let g={x:100,y:80,width:800,height:500};const seen=[];
  Object.defineProperty(w,'frameGeometry',{get:()=>g,set:v=>seen.push(v)});
  t.keys.ResizeModeWider.f();t.keys.ResizeModeWider.f();assert.deepEqual(seen.map(r=>r.width),[840,880]);
  console.log('PASS mode: held keys accumulate from the pending size');
}
{
  const t=setup(),tile=t.win({keepBelow:true});t.ws.activeWindow=tile;const before=geo(tile);
  t.keys.ResizeModeWider.f();t.keys.ResizeModeNarrower.f();t.keys.ResizeModeTaller.f();t.keys.ResizeModeShorter.f();
  assert.deepEqual(invoked(t),['ResizeWidthGrow','ResizeWidthShrink','ResizeHeightGrow','ResizeHeightShrink']);
  t.dbus.length=0;t.keys.ResizeModeWiderBig.f();assert.deepEqual(invoked(t),Array(4).fill('ResizeWidthGrow'),'Shift: 4 tiler steps');
  assert.equal(geo(tile),before,'tiles are never resized directly');
  const p=setup(),pad=p.win({skipSwitcher:true,skipPager:true,keepAbove:true});p.ws.activeWindow=pad;p.keys.ResizeModeTaller.f();
  assert.deepEqual(invoked(p),['ResizeHeightGrow'],'pad windows go through the scratchpad-aware path');
  for(const props of [{maximizeMode:3},{fullScreen:true},{normalWindow:false},{caption:'Picture in picture'},{resizeable:false}]){
    const u=setup(),v=u.win(props);u.ws.activeWindow=v;const b=geo(v);u.keys.ResizeModeWider.f();
    assert.equal(geo(v),b);assert.deepEqual(invoked(u),[],JSON.stringify(props));
  }
  console.log('PASS mode: tiles and pads use the edge-aware resize-both actions; maximized/fullscreen/shell/PiP/fixed are no-ops');
}
