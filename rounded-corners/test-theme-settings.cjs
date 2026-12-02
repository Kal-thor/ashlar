const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const qml = fs.readFileSync(__dirname + '/../kcm/ui/main.qml', 'utf8');
const start = qml.indexOf('    function applyPreset(p) {');
const end = qml.indexOf('\n    }', start) + 6;
const values = new Map(), own = 'ashlarrc', rc = 'Round-Corners';
const key = (f,g,k) => [f,g,k].join('/');
const ctx = {own,rc,Qt:{color:c=>c},withAlpha:c=>c,opaque:c=>c,
    kcm:{set:(f,g,k,v)=>values.set(key(f,g,k),v),get:(f,g,k,d)=>values.get(key(f,g,k)) ?? d},
    g:(g,k,d)=>values.get(key('kwinrc',g,k)) ?? d,
    s:(g,k,v)=>values.set(key('kwinrc',g,k),v)};
ctx.root = ctx;
vm.createContext(ctx); vm.runInContext(qml.slice(start,end),ctx);
ctx.kcm.set(own,'General','ThemeBorderGradient',true);
ctx.applyPreset({id:'theme',theme:true});
assert.equal(ctx.g(rc,'OutlineIsGradient'),true,'Returning to Follow theme must remember two-colour mode');
assert.equal(ctx.g(rc,'ActiveOutlineColor2UsePalette'),true,'Both stops must follow the theme');
ctx.kcm.set(own,'General','ThemeBorderGradient',false); ctx.applyPreset({id:'theme',theme:true});
assert.equal(ctx.g(rc,'OutlineIsGradient'),false,'One-colour selection is preserved');
ctx.applyPreset({id:'hyprland',a1:'#33ccff',a2:'#00ff99',angle:45,alpha:238,i:'#595959',ialpha:170});
assert.equal(ctx.g(rc,'ActiveOutlineColor2UsePalette'),false,'Named colour presets must not inherit the theme second stop');
console.log('PASS theme one/two-colour preference and preset isolation');
