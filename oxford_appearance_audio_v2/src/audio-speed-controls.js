(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.OxfordAudioSpeedControls = api;
  }
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  var PLAYBACK_RATES = [0.5, 0.75, 1];

  function setPlaybackRate(audio, rate) {
    if (!audio || typeof audio !== 'object') {
      throw new TypeError('An audio element is required.');
    }
    if (PLAYBACK_RATES.indexOf(rate) === -1) {
      throw new RangeError('Unsupported playback rate: ' + rate);
    }

    audio.playbackRate = rate;
    audio.defaultPlaybackRate = rate;
    return rate;
  }

  function createSpeedControls(audio, doc) {
    if (!audio || !doc || typeof doc.createElement !== 'function') {
      throw new TypeError('Both audio and a document are required.');
    }

    var controls = doc.createElement('div');
    controls.className = 'ox-speed-controls';
    controls.setAttribute('role', 'group');
    controls.setAttribute('aria-label', 'Audio playback speed');

    PLAYBACK_RATES.forEach(function (rate) {
      var button = doc.createElement('button');
      var label = rate === 1 ? '1×' : rate + '×';

      button.type = 'button';
      button.className = 'ox-speed-button' + (rate === 1 ? ' is-active' : '');
      button.textContent = label;
      button.setAttribute('aria-label', 'Playback speed ' + label);
      button.setAttribute('aria-pressed', rate === 1 ? 'true' : 'false');

      button.addEventListener('click', function (event) {
        if (event && typeof event.preventDefault === 'function') {
          event.preventDefault();
        }
        if (event && typeof event.stopPropagation === 'function') {
          event.stopPropagation();
        }

        setPlaybackRate(audio, rate);

        controls.querySelectorAll('.ox-speed-button').forEach(function (item) {
          var selected = item === button;
          item.classList.toggle('is-active', selected);
          item.setAttribute('aria-pressed', selected ? 'true' : 'false');
        });
      });

      controls.appendChild(button);
    });

    return controls;
  }

  function installAudioSpeedControls(rootElement, doc) {
    if (!rootElement || typeof rootElement.querySelectorAll !== 'function') {
      throw new TypeError('A root element with querySelectorAll is required.');
    }
    if (!doc || typeof doc.createElement !== 'function') {
      throw new TypeError('A document with createElement is required.');
    }

    var audios = rootElement.querySelectorAll('audio');
    var installed = 0;

    Array.prototype.forEach.call(audios, function (audio) {
      if (audio.dataset && audio.dataset.oxSpeedReady === '1') {
        return;
      }

      var controls = createSpeedControls(audio, doc);
      if (typeof audio.insertAdjacentElement !== 'function') {
        throw new TypeError('Audio element must support insertAdjacentElement.');
      }

      audio.insertAdjacentElement('afterend', controls);
      if (audio.dataset) {
        audio.dataset.oxSpeedReady = '1';
      }
      installed += 1;
    });

    return installed;
  }

  function registerAudioSpeedControls(options) {
    options = options || {};
    var rootElement = options.root;
    var doc = options.document;
    var hook = options.onUpdateHook;

    var callback = function () {
      return installAudioSpeedControls(rootElement, doc);
    };

    if (hook && typeof hook.push === 'function') {
      hook.push(callback);
    } else {
      callback();
    }

    return callback;
  }

  return {
    PLAYBACK_RATES: PLAYBACK_RATES.slice(),
    setPlaybackRate: setPlaybackRate,
    createSpeedControls: createSpeedControls,
    installAudioSpeedControls: installAudioSpeedControls,
    registerAudioSpeedControls: registerAudioSpeedControls
  };
}));