# Oxford Appearance Audio Controls — V2: Vitest & Coverage Engineering

This guide is stored in `docs/oxford_appearance_audio_v2/`. The runnable project is in `oxford_appearance_audio_v2/` at the repository root. Run the commands in this guide from that source directory:

```bash
cd oxford_appearance_audio_v2
```

## Objective

Migrate the V1 audio-speed controller to a Vitest-based test workflow with V8 coverage,
while preserving the reusable module, Anki templates, and the 508-note CSV.

## Requirements

- Node.js >= 20
- npm access to install development dependencies

## Install

```bash
npm install
```

The project pins `vitest` and `@vitest/coverage-v8` to compatible versions. The repository's
GitHub Actions workflow runs the automated unit, legacy, browser-smoke, and template-build
checks on relevant pull requests and pushes.

## Commands

```bash
npm test                 # Vitest unit tests
npm run test:coverage    # Vitest + V8 coverage (text, HTML, JSON)
npm run build            # Rebuild Anki Front/Back templates
npm run verify:coverage  # Coverage-gated tests followed by template build
npm run test:legacy      # Offline Node.js regression suite
npm run test:e2e         # Build templates and run Chromium browser smoke tests
```

## Coverage scope and thresholds

Only `src/audio-speed-controls.js` is included in coverage, avoiding inflated percentages
from tests, build scripts, generated templates, and CSS.

- Statements: >= 90%
- Lines: >= 90%
- Functions: 100%
- Branches: >= 85%

Reports are configured for `coverage/` in text, HTML, JSON, and JSON-summary formats.

## Test organization

- `test/audio-speed-controls.test.mjs`: Vitest suite, including rate validation, UI state,
  independent UK/US audio, hook registration, idempotence, and invalid inputs.
- `test-legacy/`: Node built-in test suite retained for offline regression verification.
- `scripts/browser-smoke.mjs`: Chromium smoke tests against generated Front/Back templates.
- `vitest.config.mjs`: V8 provider, coverage scope, report formats, and hard thresholds.

## Anki integration

Generated files are written to `dist/`:

- `front-template.html`
- `back-template.html`
- `styling.css`

Replace the templates and Styling in the exact Anki Note Type used by the deck. Do not
re-import the CSV if the 508 notes are already present.

Native Anki Desktop/AnkiMobile testing is not performed by this package's automated tests.

## Docker / Docker Compose

See the [Docker environment guide](DOCKER.md).

The container image is based on the official Playwright image. Its tag is aligned
with the pinned `playwright` npm package. This provides Node.js plus Chromium system
dependencies for unit, coverage, build, and browser smoke-test workflows.

### Prerequisites

- Docker Desktop (macOS) or Docker Engine + Docker Compose v2.
- Network access on the first build to pull the image and install npm packages.

### Build the environment

```bash
docker compose build
```

### Run tasks

```bash
# Vitest unit tests
docker compose --profile test run --rm unit

# Offline legacy regression tests
docker compose --profile test run --rm legacy

# V8 coverage (HTML + JSON + text reports in ./coverage)
docker compose --profile coverage run --rm coverage

# Rebuild Anki templates into ./dist
docker compose --profile build run --rm build

# Chromium browser smoke tests (uses local WAV fixtures; no Oxford audio network)
docker compose --profile e2e run --rm browser-e2e

# Full coverage-gated workflow: Vitest -> legacy -> browser E2E -> template build
docker compose --profile verify run --rm verify

# Interactive development shell
docker compose --profile dev run --rm dev
```

### Rebuild after dependency changes

```bash
docker compose build --no-cache
```

### Cleanup

```bash
docker compose down
```

`docker compose down -v` also removes the named `node_modules` and npm cache volumes.
Use it only when you intentionally want to discard those caches.

### Output locations

- `./coverage/` — V8 coverage reports.
- `./dist/` — generated Front/Back templates and Styling.
- `./oxford_appearance_anki.csv` — unchanged source dataset.

### Native Anki limitation

This Compose environment runs Node/Vitest and Chromium browser tests. It does not
launch the full Anki Desktop application or its mediasrv-based E2E harness. Native
Anki reviewer integration remains a separate validation step; it must not be reported
as passed based only on these container tests.
