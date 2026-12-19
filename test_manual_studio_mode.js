const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(__dirname + '/studio.html', 'utf8');
const manual = html.slice(html.indexOf('<section class="page inner-page" id="manual"'));
const tabs = manual.match(/<div class="generation-tabs" id="manualVideoModes"[^>]*>(.*?)<\/div>/s);
assert.ok(tabs, 'video mode controls exist in manual studio');
assert.match(tabs[0], /\bhidden\b/, 'tabs start hidden until mode is known');
assert.deepEqual([...tabs[1].matchAll(/data-manual-mode="([^"]+)"/g)].map(x => x[1]), ['video', 'extend']);
assert.doesNotMatch(tabs[1], /Create image/);
assert.match(html, /\[hidden\]\{display:none!important\}/);
assert.match(html, /<button data-page="image">/);
assert.match(html, /<button data-page="video">/);
assert.match(html, /if\(\['video','extend','image'\]\.includes\(page\)\)\{openManual\(page\);return\}/);
assert.match(html, /function manualControls\(reset=false\)\{[^\n]*updateManualVideoModes\(manualMode\)/);
const wrapper = {hidden:true};
const buttons = ['video','extend'].map(mode=>({dataset:{manualMode:mode},attrs:{},setAttribute(key,value){this.attrs[key]=value;}}));
const context=vm.createContext({
  $: selector => {assert.equal(selector,'#manualVideoModes');return wrapper;},
  $$: selector => {assert.equal(selector,'[data-manual-mode]');return buttons;}
});
vm.runInContext(html.slice(html.indexOf('function updateManualVideoModes('),html.indexOf('function manualControls(')),context);
for (const mode of ['video','image','extend','image','video']) {
  context.updateManualVideoModes(mode);
  assert.equal(wrapper.hidden,mode==='image');
  assert.deepEqual(buttons.map(b=>b.attrs['aria-pressed']),['video','extend'].map(v=>String(v===mode)));
}
console.log('Manual image and video studio controls passed.');
