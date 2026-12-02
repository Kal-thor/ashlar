// Execute the installed, unmodified Krohnkite LayoutStoreEntry constructor.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const file=process.env.KROHNKITE_SCRIPT || process.env.HOME+'/.local/share/kwin/scripts/krohnkite/contents/code/script.js';
const src=fs.readFileSync(file,'utf8');
const start=src.indexOf('class LayoutStoreEntry {'),end=src.indexOf('class LayoutStore {',start);
assert.ok(start>=0&&end>start,'stock layout-store source found');
const order=['SpiralLayout','BinaryTreeLayout','MonocleLayout'];
function initial(name,rules,output='eDP-1',id='d1'){
 const factories=Object.fromEntries(order.map(k=>[k,()=>({id:k})]));
 const ctx={CONFIG:{layoutOrder:order,layoutFactories:factories,screenDefaultLayout:rules.split(',').filter(Boolean)},print(){}};
 vm.createContext(ctx);vm.runInContext(src.slice(start,end)+';this.Entry=LayoutStoreEntry;',ctx);
 return new ctx.Entry(output,name,'activity',id).currentLayout.id;
}
assert.equal(initial('Desktop 1',''),'SpiralLayout');console.log('PASS stock empty overrides inherit global');
const rules=':Desktop 1:binaryTree,:Desktop 3:monocle';
assert.equal(initial('Desktop 1',rules),'BinaryTreeLayout');assert.equal(initial('Desktop 3',rules),'MonocleLayout');assert.equal(initial('Desktop 2',rules),'SpiralLayout');console.log('PASS stock names select Dwindle/Monocle without touching others');
assert.equal(initial('Desktop 3',rules,'DP-2','new-uuid'),'MonocleLayout');console.log('PASS recreated desktop and other output');
assert.equal(initial('Renamed',rules),'SpiralLayout');console.log('PASS name matching limitation');
assert.equal(initial('Desktop 1',':Desktop 1:Tile'),'SpiralLayout');console.log('PASS disabled layouts cannot be selected');
assert.equal(initial('Desktop 1',':Desktop 1:Monocle,::binaryTree'),'MonocleLayout');console.log('PASS first matching native rule wins');
