const {readFileSync,existsSync}=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=__dirname+'/contents/code/main.js';
const actions={}, calls=[], callbacks=[], timers=[];
const window={normalWindow:true,resizeable:true};
const context={workspace:{activeWindow:window},registerShortcut:(id,text,key,fn)=>actions[id]=fn,
 callDBus:(...args)=>{calls.push(args[4]);if(typeof args[5]==='function')callbacks.push(args[5]);}};
context.QTimer=function(){this.timeout={connect:fn=>this.fn=fn};this.start=()=>timers.push(this.fn);};
vm.runInNewContext(existsSync(path)?readFileSync(path,'utf8'):'',context);
assert.equal(typeof actions.ResizeBothGrow,'function','grow action must be registered');
actions.ResizeBothGrow();
assert.deepEqual(calls,['ScratchpadGrowWidth']);
callbacks.shift()();
assert.deepEqual(calls,['ScratchpadGrowWidth'],'height must wait for width configure');
timers.shift()();
assert.deepEqual(calls,['ScratchpadGrowWidth','ScratchpadGrowHeight']);
calls.length=0;
actions.ResizeBothShrink();callbacks.shift()();timers.shift()();
assert.deepEqual(calls,['ScratchpadShrinkWidth','ScratchpadShrinkHeight']);
calls.length=0;
context.workspace.activeWindow=null;actions.ResizeBothGrow();assert.equal(calls.length,0);
context.workspace.activeWindow=window;actions.ResizeBothGrow();
context.workspace.activeWindow={normalWindow:true,resizeable:true};callbacks.shift()();
assert.deepEqual(calls,['ScratchpadGrowWidth'],'do not resize a different window if focus changes');
console.log('PASS: grow, shrink, no active window, focus-change guard');
const desk={}, output={};
const tile=(x,y,width,height)=>({normalWindow:true,resizeable:true,keepBelow:true,desktops:[desk],activities:[],output,frameGeometry:{x,y,width,height}});
const left=tile(0,0,500,800), top=tile(505,0,500,395), bottom=tile(505,400,500,400);
context.workspace.currentDesktop=desk; context.workspace.currentActivity='activity';
context.workspace.windowList=()=>[left,top,bottom];
function check(w,grow,expected){calls.length=0;context.workspace.activeWindow=w;actions[grow?'ResizeBothGrow':'ResizeBothShrink']();callbacks.shift()();timers.shift()();assert.deepEqual(calls,expected);}
check(bottom,true,['ScratchpadShrinkWidth','ScratchpadShrinkHeight']);
check(bottom,false,['ScratchpadGrowWidth','ScratchpadGrowHeight']);
check(top,true,['ScratchpadShrinkWidth','ScratchpadGrowHeight']);
check(left,true,['ScratchpadGrowWidth','ScratchpadShrinkHeight']);
bottom.skipPager=true;check(bottom,true,['ScratchpadGrowWidth','ScratchpadGrowHeight']);bottom.skipPager=false;
bottom.keepBelow=false;check(bottom,true,['ScratchpadGrowWidth','ScratchpadGrowHeight']);bottom.keepBelow=true;
top.minimized=true;check(bottom,true,['ScratchpadShrinkWidth','ScratchpadShrinkHeight']);
console.log('PASS: edge sign compensation, scratchpad/floating passthrough');
// Single-axis actions for the resize mode (float-tools invokes these for tiles and pads).
{
  for (const id of ['ResizeWidthGrow','ResizeWidthShrink','ResizeHeightGrow','ResizeHeightShrink'])
    assert.equal(typeof actions[id],'function',id+' must be registered');
  const one=(w,id)=>{calls.length=0;callbacks.length=0;timers.length=0;context.workspace.activeWindow=w;actions[id]();
    assert.equal(timers.length,0,'single-axis actions must not schedule a second step');return calls.slice();};
  assert.deepEqual(one(left,'ResizeWidthGrow'),['ScratchpadGrowWidth']);
  assert.deepEqual(one(bottom,'ResizeWidthGrow'),['ScratchpadShrinkWidth'],'right-edge tile: compensated');
  assert.deepEqual(one(bottom,'ResizeHeightGrow'),['ScratchpadShrinkHeight'],'bottom-edge tile: compensated');
  assert.deepEqual(one(top,'ResizeHeightShrink'),['ScratchpadShrinkHeight']);
  assert.deepEqual(one(left,'ResizeWidthShrink'),['ScratchpadShrinkWidth']);
  bottom.keepBelow=false;assert.deepEqual(one(bottom,'ResizeHeightGrow'),['ScratchpadGrowHeight'],'floating: passthrough');bottom.keepBelow=true;
  assert.deepEqual(one(null,'ResizeWidthGrow'),[]);
  console.log('PASS: single-axis grow/shrink with edge compensation');
}
