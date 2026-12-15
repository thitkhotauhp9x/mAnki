import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const root = new URL('../', import.meta.url);
const read = (relative) => readFile(new URL(relative, root), 'utf8');

const [frontTemplate, backTemplate, css, frontField, backField] = await Promise.all([
  read('dist/front-template.html'),
  read('dist/back-template.html'),
  read('dist/styling.css'),
  read('test/fixtures/sample-front.html'),
  read('test/fixtures/sample-back.html')
]);

// Deterministic, local, short PCM WAV fixture. No Oxford network request is made.
function makeWavDataUrl() {
  const sampleRate = 8000;
  const sampleCount = 800;
  const data = Buffer.alloc(sampleCount * 2);
  for (let i = 0; i < sampleCount; i += 1) {
    const sample = Math.round(Math.sin((2 * Math.PI * 440 * i) / sampleRate) * 1200);
    data.writeInt16LE(sample, i * 2);
  }
  const wav = Buffer.alloc(44 + data.length);
  wav.write('RIFF', 0);
  wav.writeUInt32LE(36 + data.length, 4);
  wav.write('WAVE', 8);
  wav.write('fmt ', 12);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(sampleRate, 24);
  wav.writeUInt32LE(sampleRate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write('data', 36);
  wav.writeUInt32LE(data.length, 40);
  data.copy(wav, 44);
  return `data:audio/wav;base64,${wav.toString('base64')}`;
}

const localAudio = makeWavDataUrl();
const replaceRemoteAudio = (html) =>
  html.replace(/src="https:\/\/[^"]+"/g, `src="${localAudio}"`);

function render(template, front, back = '') {
  return template
    .replaceAll('{{Front}}', replaceRemoteAudio(front))
    .replaceAll('{{Back}}', back);
}

const browser = await chromium.launch({ headless: true });
const cases = [
  { name: 'Front', template: render(frontTemplate, frontField) },
  { name: 'Back', template: render(backTemplate, frontField, backField) }
];

try {
  for (const testCase of cases) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    await page.setContent(`
      <!doctype html>
      <html><head><meta charset="utf-8"><style>${css}</style></head>
      <body class="card">
        <script>window.onUpdateHook = [];</script>
        ${testCase.template}
      </body></html>
    `, { waitUntil: 'load' });

    const registered = await page.evaluate(() => window.onUpdateHook.length);
    assert.equal(registered, 1, `${testCase.name}: exactly one Anki hook callback`);

    await page.evaluate(() => window.onUpdateHook.forEach((callback) => callback()));

    assert.equal(await page.locator('audio').count(), 2, `${testCase.name}: two audio players`);
    assert.equal(await page.locator('.ox-speed-controls').count(), 2, `${testCase.name}: two control groups`);
    assert.equal(await page.locator('.ox-speed-button').count(), 6, `${testCase.name}: six speed buttons`);

    const firstControls = page.locator('.ox-speed-controls').nth(0);
    const secondAudio = page.locator('audio').nth(1);

    for (const [label, expectedRate] of [['0.5×', 0.5], ['0.75×', 0.75], ['1×', 1]]) {
      await firstControls.getByRole('button', { name: `Playback speed ${label}` }).click();
      assert.equal(
        await page.locator('audio').nth(0).evaluate((audio) => audio.playbackRate),
        expectedRate,
        `${testCase.name}: UK rate ${label}`
      );
    }

    assert.equal(
      await secondAudio.evaluate((audio) => audio.playbackRate),
      1,
      `${testCase.name}: US player remains independent`
    );

    await page.evaluate(() => window.onUpdateHook.forEach((callback) => callback()));
    assert.equal(
      await page.locator('.ox-speed-controls').count(),
      2,
      `${testCase.name}: repeated hook does not duplicate controls`
    );

    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.locator('.ox-speed-button').first().isVisible(), true);

    console.log(`PASS ${testCase.name}: hook, controls, playbackRate, independence, idempotence, mobile`);
    await page.close();
  }
} finally {
  await browser.close();
}

console.log('Browser E2E smoke tests passed.');