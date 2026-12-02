const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
function signal(){const f=[];return {connect:x=>f.push(x),emit:(...a)=>f.forEach(x=>x(...a))};}
function setup(){
 const d=[{id:'one'},{id:'two'}], wins=[], shortcuts={}; let active=null;
 const ws={desktops:d,currentDesktop:d[0],currentActivity:'work',windowList:()=>wins,windowActivated:signal(),windowRemoved:signal()};
 Object.defineProperty(ws,'activeWindow',{get:()=>active,set:w=>{active=w;if(w)w.minimized=false;ws.windowActivated.emit(w);}});
 const ctx={workspace:ws,print(){},registerShortcut:(id,title,key,fn)=>shortcuts[id]={key,fn}};
 const src=__dirname+'/contents/code/main.js';vm.runInNewContext(fs.existsSync(src)?fs.readFileSync(src,'utf8'):'',ctx);
 function win(extra={}){const w={normalWindow:true,pid:1,resourceClass:'test',desktops:[d[0]],activities:[],...extra};wins.push(w);return w;}
 return {ws,d,wins,win,shortcuts,jump:()=>shortcuts.JumpLastWindow.fn()};
}
{const t=setup(),a=t.win({skipPager:true,skipSwitcher:true}),b=t.win();t.ws.activeWindow=a;a.skipPager=false;a.skipSwitcher=false;t.ws.activeWindow=b;t.jump();assert.equal(t.ws.activeWindow,a);console.log('PASS active window taken out of pad enters history on departure');}
for(const excluded of [{skipPager:true},{skipSwitcher:true},{normalWindow:false},{popupWindow:true},{deleted:true},{resourceClass:''}]) {
 const t=setup(),a=t.win(),b=t.win(),p=t.win(excluded);t.ws.activeWindow=a;t.ws.activeWindow=b;t.ws.activeWindow=p;t.ws.activeWindow=b;t.jump();assert.equal(t.ws.activeWindow,a);console.log('PASS excludes '+JSON.stringify(excluded));
}
{const t=setup(),a=t.win(),b=t.win(),c=t.win();t.ws.activeWindow=a;t.ws.activeWindow=b;t.ws.activeWindow=c;b.skipPager=true;b.minimized=true;t.jump();assert.equal(t.ws.activeWindow,a);assert.equal(b.minimized,true);console.log('PASS never revives a newly hidden pad');}
{const t=setup(),a=t.win(),b=t.win(),c=t.win();t.ws.activeWindow=a;t.ws.activeWindow=b;t.ws.activeWindow=c;t.wins.splice(t.wins.indexOf(b),1);t.ws.windowRemoved.emit(b);t.jump();assert.equal(t.ws.activeWindow,a);console.log('PASS closed window pruned');}
{const t=setup(),a=t.win({desktops:[t.d[1]],minimized:false}),b=t.win();t.ws.activeWindow=a;t.ws.activeWindow=b;a.minimized=true;t.jump();assert.equal(t.ws.currentDesktop,t.d[1]);assert.equal(a.minimized,false);assert.equal(t.ws.activeWindow,a);console.log('PASS minimized window on another desktop');}
{const t=setup(),a=t.win({activities:['elsewhere']}),b=t.win();t.ws.activeWindow=a;t.ws.activeWindow=b;t.jump();assert.equal(t.ws.activeWindow,b);console.log('PASS other activity skipped');}
{const t=setup(),a=t.win(),b=t.win();assert.ok(t.shortcuts.JumpLastWindow,'jump action must be registered');assert.equal(t.shortcuts.JumpLastWindow.key,'Meta+Tab');t.ws.activeWindow=a;t.ws.activeWindow=b;t.jump();assert.equal(t.ws.activeWindow,a);t.jump();assert.equal(t.ws.activeWindow,b);console.log('PASS alternates two recent windows');}
