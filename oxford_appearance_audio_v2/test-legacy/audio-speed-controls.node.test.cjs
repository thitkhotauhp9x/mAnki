'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  PLAYBACK_RATES,
  setPlaybackRate,
  createSpeedControls,
  installAudioSpeedControls,
  registerAudioSpeedControls
} = require('../src/audio-speed-controls.js');

class FakeClassList {
  constructor() { this.values = new Set(); }
  add(value) { this.values.add(value); }
  remove(value) { this.values.delete(value); }
  toggle(value, force) {
    const shouldAdd = force === undefined ? !this.values.has(value) : Boolean(force);
    if (shouldAdd) this.values.add(value); else this.values.delete(value);
    return shouldAdd;
  }
  contains(value) { return this.values.has(value); }
}
class FakeElement {
  constructor(tagName) {
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.classList = new FakeClassList();
    this.dataset = {};
    this.parent = null;
    this.textContent = '';
    this.type = '';
  }
  set className(value) { this._className = value; value.split(/\s+/).filter(Boolean).forEach(v => this.classList.add(v)); }
  get className() { return this._className || ''; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  getAttribute(key) { return this.attributes[key] ?? null; }
  appendChild(child) { child.parent = this; this.children.push(child); return child; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, event = {}) { for (const fn of this.listeners[type] || []) fn({ preventDefault(){}, stopPropagation(){}, ...event }); }
  querySelectorAll(selector) {
    const result = [];
    const visit = node => {
      for (const child of node.children) {
        if ((selector === 'button' || selector === '.ox-speed-button') && child.tagName === 'BUTTON') result.push(child);
        visit(child);
      }
    };
    visit(this);
    return result;
  }
  insertAdjacentElement(position, element) {
    assert.equal(position, 'afterend');
    const siblings = this.parent.children;
    const index = siblings.indexOf(this);
    element.parent = this.parent;
    siblings.splice(index + 1, 0, element);
    return element;
  }
}
class FakeAudio extends FakeElement {
  constructor() { super('audio'); this.playbackRate = 1; this.defaultPlaybackRate = 1; }
}
class FakeDocument {
  createElement(tag) { return new FakeElement(tag); }
}
function makeRoot(audioCount = 2) {
  const root = new FakeElement('main');
  const audios = Array.from({length: audioCount}, () => new FakeAudio());
  audios.forEach(audio => root.appendChild(audio));
  root.querySelectorAll = selector => selector === 'audio' ? audios : [];
  return { root, audios, document: new FakeDocument() };
}

test('exports exactly the supported playback rates', () => {
  assert.deepEqual(PLAYBACK_RATES, [0.5, 0.75, 1]);
});

test('setPlaybackRate updates playbackRate and defaultPlaybackRate', () => {
  const audio = new FakeAudio();
  assert.equal(setPlaybackRate(audio, 0.5), 0.5);
  assert.equal(audio.playbackRate, 0.5);
  assert.equal(audio.defaultPlaybackRate, 0.5);
});

test('setPlaybackRate rejects unsupported rates', () => {
  const audio = new FakeAudio();
  assert.throws(() => setPlaybackRate(audio, 1.25), RangeError);
});

test('setPlaybackRate rejects missing audio element', () => {
  assert.throws(() => setPlaybackRate(null, 0.5), TypeError);
});

test('createSpeedControls creates three labelled buttons with 1x active by default', () => {
  const audio = new FakeAudio();
  const controls = createSpeedControls(audio, new FakeDocument());
  const buttons = controls.querySelectorAll('button');
  assert.equal(buttons.length, 3);
  assert.deepEqual(buttons.map(button => button.textContent), ['0.5×', '0.75×', '1×']);
  assert.equal(buttons[2].getAttribute('aria-pressed'), 'true');
  assert.equal(buttons[2].classList.contains('is-active'), true);
});

test('clicking each speed button updates the associated audio and active state', () => {
  const audio = new FakeAudio();
  const controls = createSpeedControls(audio, new FakeDocument());
  const buttons = controls.querySelectorAll('button');
  [0.5, 0.75, 1].forEach((rate, index) => {
    buttons[index].dispatch('click');
    assert.equal(audio.playbackRate, rate);
    assert.equal(audio.defaultPlaybackRate, rate);
    assert.equal(buttons[index].getAttribute('aria-pressed'), 'true');
    assert.equal(buttons[index].classList.contains('is-active'), true);
    buttons.filter((_, i) => i !== index).forEach(button => {
      assert.equal(button.getAttribute('aria-pressed'), 'false');
      assert.equal(button.classList.contains('is-active'), false);
    });
  });
});

test('installAudioSpeedControls adds one control group per audio element', () => {
  const {root, audios, document} = makeRoot(2);
  const count = installAudioSpeedControls(root, document);
  assert.equal(count, 2);
  assert.equal(root.children.filter(child => child.className === 'ox-speed-controls').length, 2);
  assert.ok(audios.every(audio => audio.dataset.oxSpeedReady === '1'));
});

test('installAudioSpeedControls is idempotent', () => {
  const {root, document} = makeRoot(2);
  installAudioSpeedControls(root, document);
  const count = installAudioSpeedControls(root, document);
  assert.equal(count, 0);
  assert.equal(root.children.filter(child => child.className === 'ox-speed-controls').length, 2);
});

test('installAudioSpeedControls handles a root without audio', () => {
  const {root, document} = makeRoot(0);
  assert.equal(installAudioSpeedControls(root, document), 0);
});

test('UK and US audio controls are independent', () => {
  const {root, audios, document} = makeRoot(2);
  installAudioSpeedControls(root, document);
  const ukControls = root.children.find(child => child.className === 'ox-speed-controls');
  ukControls.querySelectorAll('button')[0].dispatch('click');
  assert.equal(audios[0].playbackRate, 0.5);
  assert.equal(audios[1].playbackRate, 1);
});

test('registerAudioSpeedControls registers with Anki onUpdateHook', () => {
  const {root, document} = makeRoot(2);
  const hook = [];
  const callback = registerAudioSpeedControls({root, document, onUpdateHook: hook});
  assert.equal(hook.length, 1);
  assert.equal(typeof callback, 'function');
  assert.equal(root.children.filter(child => child.className === 'ox-speed-controls').length, 0);
  hook[0]();
  assert.equal(root.children.filter(child => child.className === 'ox-speed-controls').length, 2);
});

test('registerAudioSpeedControls uses immediate fallback without hook', () => {
  const {root, document} = makeRoot(2);
  registerAudioSpeedControls({root, document, onUpdateHook: null});
  assert.equal(root.children.filter(child => child.className === 'ox-speed-controls').length, 2);
});