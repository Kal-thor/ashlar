// Offline tests for kwin/splits (dwindle preselect): node kwin/dwindle-splits/test.cjs
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const MAIN=__dirname+'/contents/code/main.js';
function signal(){const f=[];const s=(...a)=>f.forEach(x=>x(...a));s.connect=x=>f.push(x);s.disconnect=x=>{const i=f.indexOf(x);if(i>=0)f.splice(i,1);};return s;}
function setup(config={}){
  const timers=[],keys={},dbus=[],logs=[];
  const d1={id:'d1'},d2={id:'d2'};
  const ws={activeWindow:null,currentDesktop:d1,windows:[],windowRemoved:signal(),windowAdded:signal(),
    windowActivated:signal(),currentDesktopChanged:signal(),windowList(){return this.windows;}};
  const ctx={workspace:ws,readConfig:(k,d)=>k in config?config[k]:d,print:(...a)=>logs.push(a.join(' ')),
    callDBus:(...a)=>dbus.push(a),registerShortcut:(id,t,k,f)=>keys[id]={key:k,title:t,f},
    QTimer:function(){this.timeout={connect:f=>this.f=f};this.start=()=>timers.push(this.f);}};
  vm.runInNewContext(fs.existsSync(MAIN)?fs.readFileSync(MAIN,'utf8'):'',ctx);
  const t={ws,keys,dbus,logs,d1,d2,
    flush(limit=1000){let n=0;while(timers.length&&n++<limit)timers.shift()();assert.ok(n<limit,'timers must stop');},
    tick(n){for(let i=0;i<n&&timers.length;i++)timers.shift()();},
    invoked(){return dbus.filter(a=>a[3]==='invokeShortcut').map(a=>a[4]);},
    osd(){return dbus.filter(a=>a[3]==='showText').map(a=>a[5]);},
    win(extra={}){const w=Object.assign({normalWindow:true,caption:'W',deleted:false,popupWindow:false,skipPager:false,
      skipSwitcher:false,keepAbove:false,keepBelow:true,minimized:false,onAllDesktops:false,desktops:[d1],
      frameGeometry:{x:10,y:10,width:1900,height:1030}},extra);ws.windows.push(w);return w;},
    // A new window: Krohnkite has already made it a tile (keepBelow) inside windowAdded.
    open(extra={}){const w=t.win(Object.assign({caption:'new',frameGeometry:{x:400,y:300,width:640,height:480}},extra));
      ws.windowAdded(w);return w;}};
  return t;
}
const WIDE={x:10,y:10,width:1900,height:1030};
// Krohnkite's split of WIDE (horizontal, new window second) and of a tall tile (vertical).
const LEFT={x:10,y:10,width:947,height:1030},RIGHT={x:962,y:10,width:948,height:1030};
const TOP={x:962,y:10,width:948,height:512},BOTTOM={x:962,y:527,width:948,height:513};

{
  const t=setup();
  assert.equal(t.keys.PreselectLeft?.key,'Meta+Ctrl+Shift+H');assert.equal(t.keys.PreselectDown?.key,'Meta+Ctrl+Shift+J');
  assert.equal(t.keys.PreselectUp?.key,'Meta+Ctrl+Shift+K');assert.equal(t.keys.PreselectRight?.key,'Meta+Ctrl+Shift+L');
  console.log('PASS registration: preselect on Meta+Ctrl+Shift+H/J/K/L');
}
{
  const t=setup(),a=t.win();t.ws.activeWindow=a;
  t.keys.PreselectDown.f();assert.match(t.osd().at(-1),/below/i,'OSD names the direction');
  t.keys.PreselectDown.f();assert.match(t.osd().at(-1),/clear|cancel/i,'same key again clears it');
  const w=t.open({frameGeometry:RIGHT});a.frameGeometry=LEFT;t.flush();
  assert.deepEqual(t.invoked(),[],'cleared preselection does nothing');
  const u=setup({PreselectOsd:false}),b=u.win();u.ws.activeWindow=b;u.keys.PreselectDown.f();
  assert.deepEqual(u.osd(),[],'OSD can be turned off');
  console.log('PASS arm: OSD shows the direction, pressing it again clears, OSD optional');
}
for(const [name,props] of [['floating',{keepBelow:false}],['pad',{keepBelow:false,keepAbove:true,skipSwitcher:true,skipPager:true}],
    ['minimized',{minimized:true}]]){
  const t=setup(),a=t.win(props);t.ws.activeWindow=a;t.keys.PreselectDown.f();
  const w=t.open({frameGeometry:RIGHT});t.ws.activeWindow=w;a.frameGeometry=LEFT;t.flush();
  assert.deepEqual(t.invoked(),[],name+' anchor is ignored');
}
console.log('PASS arm: floating, pad and minimized windows cannot be preselected');

// The new window W lands second along the longer side (Krohnkite's dwindle rule);
// the script then flips (RotatePart) and/or swaps (move toward the lone sibling).
const cases=[
  // anchor rect, Krohnkite result (anchor, new), preselect, active, expected invokes
  ['wide right',WIDE,LEFT,RIGHT,'PreselectRight','new',[]],
  ['wide down',WIDE,LEFT,RIGHT,'PreselectDown','new',['KrohnkiteRotatePart']],
  ['wide left',WIDE,LEFT,RIGHT,'PreselectLeft','new',['KrohnkiteShiftLeft']],
  ['wide up',WIDE,LEFT,RIGHT,'PreselectUp','new',['KrohnkiteRotatePart','KrohnkiteShiftUp']],
  ['tall down',RIGHT,TOP,BOTTOM,'PreselectDown','new',[]],
  ['tall right',RIGHT,TOP,BOTTOM,'PreselectRight','new',['KrohnkiteRotatePart']],
  ['tall up',RIGHT,TOP,BOTTOM,'PreselectUp','new',['KrohnkiteShiftUp']],
  ['tall left',RIGHT,TOP,BOTTOM,'PreselectLeft','new',['KrohnkiteRotatePart','KrohnkiteShiftLeft']],
  ['wide left, anchor kept focus',WIDE,LEFT,RIGHT,'PreselectLeft','anchor',['KrohnkiteShiftRight']],
  ['wide up, anchor kept focus',WIDE,LEFT,RIGHT,'PreselectUp','anchor',['KrohnkiteRotatePart','KrohnkiteShiftDown']],
];
for(const [name,old,anchorAfter,newAfter,key,active,expected] of cases){
  const t=setup(),a=t.win({frameGeometry:Object.assign({},old)});t.ws.activeWindow=a;t.keys[key].f();
  const w=t.open();
  if(active==='new'){t.ws.activeWindow=w;t.ws.windowActivated(w);}
  a.frameGeometry=Object.assign({},anchorAfter);w.frameGeometry=Object.assign({},newAfter);
  t.flush();
  assert.deepEqual(t.invoked(),expected,name);
  // one-shot: the next window is untouched
  const x=t.open();t.flush();assert.deepEqual(t.invoked(),expected,name+' (one-shot)');
}
console.log('PASS apply: all four directions from wide and tall tiles, with focus on the new window or the anchor');
{
  // A window that floats (dialog) does not use up the preselection; the next tile does.
  const t=setup(),a=t.win();t.ws.activeWindow=a;t.keys.PreselectDown.f();
  const d=t.open({keepBelow:false});t.flush();assert.deepEqual(t.invoked(),[]);
  const w=t.open();t.ws.activeWindow=w;t.ws.windowActivated(w);a.frameGeometry=LEFT;w.frameGeometry=RIGHT;t.flush();
  assert.deepEqual(t.invoked(),['KrohnkiteRotatePart']);
  console.log('PASS apply: floating new windows keep the preselection for the next tile');
}
{
  // Not a dwindle split of the anchor (other layout): dropped after the settle time, nothing invoked.
  const t=setup({PreselectSettleMs:100}),a=t.win(),b=t.win({frameGeometry:{x:5,y:5,width:100,height:100}});
  t.ws.activeWindow=a;t.keys.PreselectDown.f();
  const w=t.open();t.ws.activeWindow=w;t.ws.windowActivated(w);
  a.frameGeometry={x:10,y:10,width:620,height:1030};w.frameGeometry={x:1300,y:10,width:610,height:1030};
  b.frameGeometry={x:640,y:10,width:650,height:1030};t.flush();
  assert.deepEqual(t.invoked(),[]);assert.ok(t.logs.some(l=>/not a dwindle split/.test(l)),t.logs.join('\n'));
  console.log('PASS apply: results that are not a split of the anchor are left alone');
}
{
  // Settles a few ticks later (Wayland clients ack the new size asynchronously).
  const t=setup(),a=t.win();t.ws.activeWindow=a;t.keys.PreselectDown.f();
  const w=t.open();t.ws.activeWindow=w;t.ws.windowActivated(w);
  t.tick(3);assert.deepEqual(t.invoked(),[],'nothing before the tiles settle');
  a.frameGeometry=LEFT;w.frameGeometry=RIGHT;t.flush();
  assert.deepEqual(t.invoked(),['KrohnkiteRotatePart']);
  console.log('PASS apply: waits for both tiles to settle');
}
{
  const cancels=[
    ['focus moved to another window',(t,a,o)=>{t.ws.activeWindow=o;t.ws.windowActivated(o);}],
    ['desktop switched',(t)=>{t.ws.currentDesktop=t.d2;t.ws.currentDesktopChanged();t.ws.currentDesktop=t.d1;}],
    ['anchor closed',(t,a)=>{a.deleted=true;t.ws.windowRemoved(a);}],
  ];
  for(const [name,act] of cancels){
    const t=setup(),o=t.win({frameGeometry:{x:5,y:5,width:10,height:10}}),a=t.win();t.ws.activeWindow=a;t.keys.PreselectDown.f();
    act(t,a,o);
    const w=t.open();t.ws.activeWindow=w;t.ws.windowActivated(w);a.frameGeometry=LEFT;w.frameGeometry=RIGHT;t.flush();
    assert.deepEqual(t.invoked(),[],name+' cancels');
  }
  console.log('PASS cancel: focus change, desktop switch and closing the anchor clear the preselection');
}
{
  // KWin may activate a new window before announcing it with windowAdded.
  const t=setup(),a=t.win();t.ws.activeWindow=a;t.keys.PreselectDown.f();
  const w=t.win({caption:'new',frameGeometry:{x:400,y:300,width:640,height:480}});
  t.ws.activeWindow=w;t.ws.windowActivated(w);t.ws.windowAdded(w);a.frameGeometry=LEFT;w.frameGeometry=RIGHT;t.flush();
  assert.deepEqual(t.invoked(),['KrohnkiteRotatePart']);
  console.log('PASS apply: a new window activated before windowAdded does not cancel');
}
{
  const t=setup(),a=t.win();t.ws.activeWindow=a;t.keys.PreselectDown.f();
  const w=t.open({desktops:[t.d2]});t.flush();assert.deepEqual(t.invoked(),[],'other desktop ignored');
  const v=t.open();t.ws.activeWindow=v;t.ws.windowActivated(v);a.frameGeometry=LEFT;v.frameGeometry=RIGHT;t.flush();
  assert.deepEqual(t.invoked(),['KrohnkiteRotatePart'],'still armed for this desktop');
  console.log('PASS apply: windows opening on another desktop do not use it up');
}
