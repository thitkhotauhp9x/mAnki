'use strict';

const fs = require('node:fs');
const path = require('node:path');

const projectRoot = path.resolve(__dirname, '..');
const sourceDir = path.join(projectRoot, 'src');
const templateDir = path.join(projectRoot, 'templates');
const outputDir = path.join(projectRoot, 'dist');

fs.mkdirSync(outputDir, { recursive: true });

const moduleSource = fs.readFileSync(
  path.join(sourceDir, 'audio-speed-controls.js'),
  'utf8'
);

const bootCode = `
(function () {
  if (typeof window !== 'undefined' && window.__oxfordAudioSpeedHookRegistered) {
    return;
  }

  var hook = typeof onUpdateHook !== 'undefined' ? onUpdateHook : null;

  window.OxfordAudioSpeedControls.registerAudioSpeedControls({
    root: document,
    document: document,
    onUpdateHook: hook
  });

  if (hook && typeof hook.push === 'function') {
    window.__oxfordAudioSpeedHookRegistered = true;
  }
})();
`;

['front-template.html', 'back-template.html'].forEach(function (name) {
  var template = fs.readFileSync(path.join(templateDir, name), 'utf8');
  template = template.replace(/<script>[\\s\\S]*?<\\/script>/gi, '').trim();
  var result = template + '\\n\\n<script>\\n' + moduleSource + '\\n' + bootCode + '\\n</script>\\n';
  fs.writeFileSync(path.join(outputDir, name), result, 'utf8');
});

fs.copyFileSync(
  path.join(projectRoot, 'styling.css'),
  path.join(outputDir, 'styling.css')
);

console.log('Built Front/Back templates and copied Styling CSS.');
