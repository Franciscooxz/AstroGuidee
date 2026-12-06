const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('static/astro/js/audio.js', 'utf8');
function setup(saved, blocked = false) {
  const elements = {}, listeners = {}, voices = [];
  let contexts = 0;
  function element(id) {
    return elements[id] ||= {value: 25, handlers: {}, addEventListener(type, fn) { this.handlers[type] = fn; }, setAttribute() {}};
  }
  const document = {hidden: false, getElementById: element, addEventListener(type, fn) {listeners[type] = fn;}};
  class AudioContext {
    constructor() { contexts++; this.state = 'suspended'; this.currentTime = 0; }
    async resume() { if (blocked) throw Error('blocked'); await Promise.resolve(); this.state = 'running'; }
    createOscillator() { const voice = {frequency:{}, connect(){}, disconnect(){}, start(){ voices.push(this); }, stop(){this.stopped=true;}}; return voice; }
    createGain() { return {gain:{setValueAtTime(){},linearRampToValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){}}; }
  }
  const window = {AudioContext};
  vm.runInNewContext(source, {window, document, localStorage:{getItem(){return JSON.stringify(saved);},setItem(){}}});
  return {elements, voices, listeners, window, contexts:()=>contexts, async click(id) {element(id).handlers.click({isTrusted:true}); await new Promise(setImmediate);}};
}
test('does not autoplay; enabling waits for resume and plays confirmation', async () => {
  const s=setup(); assert.equal(s.contexts(),0); await s.click('audioToggle'); assert.equal(s.voices.length,3);
});
test('first interaction at audio time zero is not discarded', async () => {
  const s=setup({enabled:true,volume:.25});
  const button={disabled:false,classList:{contains(){return false;}}};
  await s.listeners.click({isTrusted:true,target:{closest(selector){return selector.includes('.audio-controls')?null:button;}}});
  assert.equal(s.voices.length,1);
});
test('test button recovers mute and zero volume; disabling prevents later effects', async () => {
  const s=setup({enabled:false,volume:0}); await s.click('audioTest'); assert.equal(s.voices.length,3);
  await s.click('audioToggle'); s.window.AstroAudio.play('complete'); assert.equal(s.voices.length,3);
  assert.ok(s.voices.every(v=>v.stopped));
});
test('blocked audio reports a retry instruction without throwing', async () => {
  const s=setup(null,true); await s.click('audioTest'); assert.equal(s.voices.length,0);
  assert.match(s.elements.audioStatus.textContent,/bloqueó/);
});
test('synthetic clicks cannot unlock audio', async () => {
  const s=setup({enabled:true,volume:.25}); await s.listeners.pointerdown({isTrusted:false}); assert.equal(s.contexts(),0);
});
