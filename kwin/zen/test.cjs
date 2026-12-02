// Offline tests for kwin/zen (fake KWin): node kwin/zen/test.cjs
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
function signal() { const f = []; const s = (...a) => f.forEach(x => x(...a)); s.connect = x => f.push(x); return s; }
function setup(cfg = {}, startupReply = false) {
    const timers = [], keys = {}, calls = [];
    const d1 = {id: 'id-1', name: 'Desktop 1', nameChanged: signal()}, d2 = {id: 'id-2', name: 'Desktop 2', nameChanged: signal()};
    const ws = {currentDesktop: d1, desktops: [d1, d2], desktopsChanged: signal()};
    const options = {configChanged: signal()};
    const ctx = {workspace: ws, options, print: () => {}, readConfig: (k, d) => (k in cfg ? cfg[k] : d),
        registerShortcut: (id, t, k, f) => keys[id] = {key: k, title: t, f},
        callDBus: (...a) => { calls.push(a); const cb = a[a.length - 1];
            if (typeof cb === 'function') cb(a[3] === 'ZenStartup' ? startupReply : true); },
        QTimer: function () { this.timeout = {connect: f => this.f = f}; this.start = () => { if (!timers.includes(this)) timers.push(this); }; }};  // start() restarts, like QTimer
    vm.runInNewContext(fs.readFileSync(__dirname + '/contents/code/main.js', 'utf8'), ctx);
    return {ws, keys, calls, options, d1, d2, flush() { while (timers.length) timers.shift().f(); },
        methods() { return calls.map(c => c[3]); }};
}
{
    const t = setup();
    assert.equal(t.keys.ZenToggle.key, 'Meta+Z');
    assert.deepEqual(t.methods(), ['ZenStartup']);
    assert.deepEqual(t.calls[0].slice(0, 3), ['io.github.kal_thor.Ashlar.Helper', '/', 'io.github.kal_thor.Ashlar.Helper']);
    console.log('PASS registers Meta+Z and asks the helper to undo a stale Zen at load');
}
{
    const t = setup();
    t.ws.currentDesktop = t.d2;
    t.keys.ZenToggle.f();
    const c = t.calls[1];
    assert.equal(c[3], 'ZenToggle');
    assert.equal(c[4], 'id-2');
    assert.deepEqual(JSON.parse(c[5]), [{id: 'id-1', name: 'Desktop 1'}, {id: 'id-2', name: 'Desktop 2'}]);
    console.log('PASS toggle sends the current desktop id and all desktop names');
}
{
    const t = setup({}, false);   // helper says: Zen is off
    t.options.configChanged(); t.flush();
    assert.deepEqual(t.methods(), ['ZenStartup']);
    t.keys.ZenToggle.f();
    t.options.configChanged(); t.ws.desktopsChanged(); t.flush();
    assert.deepEqual(t.methods(), ['ZenStartup', 'ZenToggle', 'ZenSync']);
    console.log('PASS settings/desktop changes sync only while Zen may be on, debounced to one call');
}
{
    const t = setup({}, true);
    t.d2.name = 'Code'; t.d2.nameChanged(); t.flush();
    assert.equal(t.methods().filter(m => m === 'ZenSync').length, 1);
    assert.match(t.calls[t.calls.length - 1][4], /"Code"/);
    const d3 = {id: 'id-3', name: 'Desktop 3', nameChanged: signal()};
    t.ws.desktops.push(d3); t.ws.desktopsChanged(); t.flush();
    d3.nameChanged(); t.flush();
    assert.equal(t.methods().filter(m => m === 'ZenSync').length, 3);
    console.log('PASS renames (also of new desktops) re-sync the per-desktop gap names');
}
