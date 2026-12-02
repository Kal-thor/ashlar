const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const main = path.join(__dirname, 'contents/code/main.js');
assert.ok(fs.existsSync(main), 'smart-gaps shortcut script missing');
const calls = [], shortcuts = {};
vm.runInNewContext(fs.readFileSync(main, 'utf8'), {
 registerShortcut(id, title, key, fn) { shortcuts[id] = {key, fn}; },
 callDBus(...args) { calls.push(args); }
});
assert.equal(shortcuts.SmartGapsToggle.key, 'Meta+Shift+Z');
shortcuts.SmartGapsToggle.fn();
assert.deepEqual(calls[0], ['io.github.kal_thor.Ashlar.Helper','/','io.github.kal_thor.Ashlar.Helper','SmartGapsToggle']);
console.log('PASS smart-gaps shortcut calls persistent baseline helper');
