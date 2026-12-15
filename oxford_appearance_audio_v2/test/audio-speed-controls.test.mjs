import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import audioModule from '../src/audio-speed-controls.js';

const {
  PLAYBACK_RATES,
  setPlaybackRate,
  createSpeedControls,
  installAudioSpeedControls,
  registerAudioSpeedControls
} = audioModule;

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
  set className(value) {
    this._className = value;
    value.split(/\s+/).filter(Boolean).forEach(v => this.classList.add(v));
  }
  get className() { return this._className || ''; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  getAttribute(key) { return this.attributes[key] ?? null; }
  appendChild(child) { child.parent = this; this.children.push(child); return child; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, event = {}) {
    for (const fn of this.listeners[type] || []) fn(event);
  }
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
    expect(position).toBe('afterend');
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
function makeRoot(audioCount = 2, options = {}) {
  const root = new FakeElement('main');
  const audios = Array.from({ length: audioCount }, () => new FakeAudio());
  audios.forEach(audio => root.appendChild(audio));
  root.querySelectorAll = selector => selector === 'audio' ? audios : [];
  if (options.withoutDataset) audios.forEach(audio => { audio.dataset = null; });
  if (options.withoutInsertAdjacentElement) audios.forEach(audio => { audio.insertAdjacentElement = undefined; });
  return { root, audios, document: new FakeDocument() };
}
const clickEvent = () => ({ preventDefault() {}, stopPropagation() {} });

describe('Oxford audio speed controls', () => {
  it('exposes a browser global when loaded without CommonJS module support', () => {
    const source = readFileSync(new URL('../src/audio-speed-controls.js', import.meta.url), 'utf8');
    const browserContext = {};
    runInNewContext(source, browserContext);
    expect(browserContext.OxfordAudioSpeedControls.PLAYBACK_RATES).toEqual([0.5, 0.75, 1]);
  });

  it('exposes only the supported playback rates', () => {
    expect(PLAYBACK_RATES).toEqual([0.5, 0.75, 1]);
  });

  it.each([0.5, 0.75, 1])('sets playbackRate and defaultPlaybackRate to %s', rate => {
    const audio = new FakeAudio();
    expect(setPlaybackRate(audio, rate)).toBe(rate);
    expect(audio.playbackRate).toBe(rate);
    expect(audio.defaultPlaybackRate).toBe(rate);
  });

  it('rejects a missing audio element', () => {
    expect(() => setPlaybackRate(null, 0.5)).toThrow(TypeError);
  });

  it('rejects unsupported playback rates', () => {
    expect(() => setPlaybackRate(new FakeAudio(), 1.25)).toThrow(RangeError);
  });

  it('rejects invalid audio or document arguments when creating controls', () => {
    expect(() => createSpeedControls(null, new FakeDocument())).toThrow(TypeError);
    expect(() => createSpeedControls(new FakeAudio(), null)).toThrow(TypeError);
    expect(() => createSpeedControls(new FakeAudio(), {})).toThrow(TypeError);
  });

  it('creates three accessible buttons and selects 1x initially', () => {
    const controls = createSpeedControls(new FakeAudio(), new FakeDocument());
    const buttons = controls.querySelectorAll('button');
    expect(buttons.map(button => button.textContent)).toEqual(['0.5×', '0.75×', '1×']);
    expect(buttons.map(button => button.getAttribute('aria-pressed'))).toEqual(['false', 'false', 'true']);
    expect(buttons[2].classList.contains('is-active')).toBe(true);
    expect(controls.getAttribute('role')).toBe('group');
  });

  it('updates audio rate and selected state when each button is clicked', () => {
    const audio = new FakeAudio();
    const controls = createSpeedControls(audio, new FakeDocument());
    const buttons = controls.querySelectorAll('button');
    [0.5, 0.75, 1].forEach((rate, index) => {
      buttons[index].dispatch('click', clickEvent());
      expect(audio.playbackRate).toBe(rate);
      expect(audio.defaultPlaybackRate).toBe(rate);
      expect(buttons[index].getAttribute('aria-pressed')).toBe('true');
      expect(buttons[index].classList.contains('is-active')).toBe(true);
      buttons.filter((_, i) => i !== index).forEach(button => {
        expect(button.getAttribute('aria-pressed')).toBe('false');
        expect(button.classList.contains('is-active')).toBe(false);
      });
    });
  });

  it('handles null click events without preventDefault or stopPropagation methods', () => {
    const audio = new FakeAudio();
    const controls = createSpeedControls(audio, new FakeDocument());
    controls.querySelectorAll('button')[0].dispatch('click', null);
    expect(audio.playbackRate).toBe(0.5);
  });

  it('handles click events without preventDefault or stopPropagation methods', () => {
    const audio = new FakeAudio();
    const controls = createSpeedControls(audio, new FakeDocument());
    controls.querySelectorAll('button')[0].dispatch('click', {});
    expect(audio.playbackRate).toBe(0.5);
  });

  it('installs one control group for each audio element', () => {
    const { root, audios, document } = makeRoot(2);
    expect(installAudioSpeedControls(root, document)).toBe(2);
    expect(root.children.filter(child => child.className === 'ox-speed-controls')).toHaveLength(2);
    expect(audios.every(audio => audio.dataset.oxSpeedReady === '1')).toBe(true);
  });

  it('does not duplicate controls when installation runs more than once', () => {
    const { root, document } = makeRoot(2);
    installAudioSpeedControls(root, document);
    expect(installAudioSpeedControls(root, document)).toBe(0);
    expect(root.children.filter(child => child.className === 'ox-speed-controls')).toHaveLength(2);
  });

  it('handles a root with no audio elements', () => {
    const { root, document } = makeRoot(0);
    expect(installAudioSpeedControls(root, document)).toBe(0);
  });

  it('rejects invalid root and document arguments during installation', () => {
    const { root, document } = makeRoot(0);
    expect(() => installAudioSpeedControls(null, document)).toThrow(TypeError);
    expect(() => installAudioSpeedControls({}, document)).toThrow(TypeError);
    expect(() => installAudioSpeedControls(root, null)).toThrow(TypeError);
    expect(() => installAudioSpeedControls(root, {})).toThrow(TypeError);
  });

  it('rejects audio elements without insertAdjacentElement', () => {
    const { root, document } = makeRoot(1, { withoutInsertAdjacentElement: true });
    expect(() => installAudioSpeedControls(root, document)).toThrow(TypeError);
  });

  it('supports audio elements without dataset', () => {
    const { root, document } = makeRoot(1, { withoutDataset: true });
    expect(installAudioSpeedControls(root, document)).toBe(1);
  });

  it('keeps UK and US audio controls independent', () => {
    const { root, audios, document } = makeRoot(2);
    installAudioSpeedControls(root, document);
    const ukControls = root.children.find(child => child.className === 'ox-speed-controls');
    ukControls.querySelectorAll('button')[0].dispatch('click', clickEvent());
    expect(audios[0].playbackRate).toBe(0.5);
    expect(audios[1].playbackRate).toBe(1);
  });

  it('registers exactly one callback with Anki onUpdateHook', () => {
    const { root, document } = makeRoot(2);
    const hook = [];
    const callback = registerAudioSpeedControls({ root, document, onUpdateHook: hook });
    expect(hook).toHaveLength(1);
    expect(callback).toBeTypeOf('function');
    expect(root.children.filter(child => child.className === 'ox-speed-controls')).toHaveLength(0);
    hook[0]();
    expect(root.children.filter(child => child.className === 'ox-speed-controls')).toHaveLength(2);
  });

  it('uses immediate initialization when hook exists but has no push method', () => {
    const { root, document } = makeRoot(1);
    registerAudioSpeedControls({ root, document, onUpdateHook: {} });
    expect(root.children.filter(child => child.className === 'ox-speed-controls')).toHaveLength(1);
  });

  it('uses immediate initialization when Anki hook is unavailable', () => {
    const { root, document } = makeRoot(2);
    registerAudioSpeedControls({ root, document, onUpdateHook: null });
    expect(root.children.filter(child => child.className === 'ox-speed-controls')).toHaveLength(2);
  });

  it('accepts omitted options and safely reports invalid required dependencies', () => {
    expect(() => registerAudioSpeedControls()).toThrow(TypeError);
  });
});