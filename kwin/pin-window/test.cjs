const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
function signal(){const f=[];const s=(...a)=>f.forEach(x=>x(...a));s.connect=x=>f.push(x);return s;}
function setup(){const timers=[],keys={},calls=[];const d={id:'one'},d2={id:'two'};const ws={activeWindow:null,currentDesktop:d,desktops:[d,d2],windowRemoved:signal(),clientArea:()=>({x:0,y:0,width:1920,height:1050})};
 const ctx={workspace:ws,readConfig:(k,d)=>d,print:()=>{},registerShortcut:(id,t,k,f)=>keys[id]={key:k,f},callDBus:(...a)=>calls.push(a),QTimer:function(){this.timeout={connect:f=>this.f=f};this.start=()=>timers.push(this.f);}};
 vm.runInNewContext(fs.readFileSync(__dirname+'/contents/code/main.js','utf8'),ctx);
 return {ws,keys,calls,flush(){while(timers.length)timers.shift()();},win(extra={}){return Object.assign({normalWindow:true,resourceClass:'test',caption:'Test',deleted:false,dialog:false,transient:false,skipPager:false,skipSwitcher:false,skipTaskbar:false,keepAbove:false,keepBelow:true,onAllDesktops:false,desktops:[d],frameGeometry:{x:20,y:16,width:1880,height:1018},skipSwitcherChanged:signal(),keepAboveChanged:signal(),interactiveMoveResizeFinished:signal()},extra);}};}
{
const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.PinWindow.f();t.flush();
assert.equal(t.keys.PinWindow.key,'Meta+Ctrl+P');assert.ok(w.skipPager&&w.onAllDesktops&&w.keepAbove);assert.equal(w.skipTaskbar,false);assert.equal(w.skipSwitcher,false);assert.equal(w.frameGeometry.width,1152);console.log('PASS pin tiled window floats, stays taskbar-visible and gets 60% size');
w.keepAbove=false;w.keepAboveChanged();t.flush();assert.ok(w.keepAbove);console.log('PASS reasserts layer after tiler commit');
t.ws.currentDesktop=t.ws.desktops[1];t.keys.PinWindow.f();t.flush();assert.equal(w.skipPager,false);assert.equal(w.keepAbove,false);assert.equal(w.onAllDesktops,false);assert.equal(w.desktops[0],t.ws.desktops[0]);console.log('PASS unpin restores flags on original desktop');
}
{
const t=setup(),w=t.win({keepBelow:false,keepAbove:true});t.ws.activeWindow=w;let before=JSON.stringify(w.frameGeometry);t.keys.PinWindow.f();t.flush();assert.equal(JSON.stringify(w.frameGeometry),before);assert.equal(w.skipPager,false);t.keys.PinWindow.f();t.flush();assert.equal(w.keepAbove,true);assert.equal(t.calls.length,0);console.log('PASS floating windows keep size and original above flag');
}
for(const props of [{skipPager:true},{caption:'Picture-in-Picture'},{normalWindow:false},{transient:true}]){const t=setup(),w=t.win(props);t.ws.activeWindow=w;const before=JSON.stringify([w.skipPager,w.onAllDesktops,w.keepAbove]);t.keys.PinWindow.f();t.flush();assert.equal(JSON.stringify([w.skipPager,w.onAllDesktops,w.keepAbove]),before);}console.log('PASS pads, PiP, shell windows and transients left alone');
{
const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.PinWindow.f();w.interactiveMoveResizeFinished();w.frameGeometry={x:100,y:100,width:700,height:600};t.flush();assert.equal(w.frameGeometry.width,700);t.ws.windowRemoved(w);w.deleted=true;t.flush();console.log('PASS user move is not overwritten; closing safe');
}
{
const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.PinWindow.f();t.flush();
w.skipSwitcher=true;w.skipSwitcherChanged();w.keepAbove=false;w.keepAboveChanged();t.flush();
assert.equal(w.keepAbove,false);t.keys.UnpinAllWindows.f();assert.equal(w.skipPager,true);
console.log('PASS scratchpad takeover releases pin ownership without altering pad flags');
}
{
const t=setup(),w=t.win({onAllDesktops:true,keepBelow:false,keepAbove:true});t.ws.activeWindow=w;
t.keys.PinWindow.f();t.flush();t.keys.UnpinAllWindows.f();assert.ok(w.onAllDesktops&&w.keepAbove);
console.log('PASS originally all-desktops and on-top state survives restore-all');
}
{
const t=setup(),w=t.win();t.ws.activeWindow=w;t.keys.PinWindow.f();t.flush();
t.ws.desktops.shift();t.ws.currentDesktop=t.ws.desktops[0];t.keys.PinWindow.f();
assert.equal(w.desktops[0],t.ws.currentDesktop);console.log('PASS removed source desktop falls back to current');
}

