# Docker / Docker Compose Setup — Oxford Appearance Audio V2

## Scope

Containerize the V2 development, build, test, coverage, and browser-smoke workflows.
The existing V1/V2 source and 508-note CSV are preserved.

## Added artifacts

- `Dockerfile`: pinned Playwright base image `mcr.microsoft.com/playwright:v1.66.0-noble`.

- `compose.yaml`: seven task-oriented services: unit, legacy, coverage, build, browser-e2e, verify, dev.

- `.dockerignore` and `.env.example`.

- `scripts/browser-smoke.mjs`: browser smoke test using deterministic local WAV audio.

- `test/fixtures/sample-front.html` and `sample-back.html`.

- Updated package scripts and Docker usage documentation.

## SMART acceptance checks

| KPI | Target | Actual evidence | Status |

| --- | --- | --- | --- |

| Docker configuration | Dockerfile + Compose services for test/build/coverage/E2E/dev | Files created; Compose YAML parsed; 7 services and commands validated | PASS (static) |

| Offline regression/build | Legacy tests and template build pass | Node test runner 12/12; `npm run build` exit 0 | PASS |

| Browser E2E container workflow | Playwright smoke test wired to Compose | Script syntax checked; Playwright package not installed locally; Docker unavailable | PARTIAL |

| Data integrity | Preserve 508 notes byte-for-byte | 508 rows, Front/Back complete; SHA-256 `e031a5f1f072aa946d88843caba5a671033224c435acaa2c7df5f9cf2cfc0ccd` | PASS |

## Important execution limitation

This execution environment does not contain Docker or Docker Compose (`docker: command not found`).
Therefore the image was not built, containers were not started, and `docker compose config`
could not be run. The Compose YAML was parsed with PyYAML and checked structurally only.
Vitest and Playwright are declared as exact direct development dependency versions, but
were not installed here; `npm test` reports `vitest: not found` and browser E2E reports
`Cannot find package 'playwright'`.

## Run on the user's Mac

```zsh

cd oxford_appearance_audio_v2

# Build the container image and install project dependencies inside it.

docker compose build

# Unit tests, legacy tests, coverage, browser E2E, and template build.

docker compose --profile verify run --rm verify

```

Individual tasks:

```zsh

docker compose --profile test run --rm unit
docker compose --profile test run --rm legacy
docker compose --profile coverage run --rm coverage
docker compose --profile build run --rm build
docker compose --profile e2e run --rm browser-e2e
docker compose --profile dev run --rm dev

```

Reports are written to host-mounted `coverage/`; built templates are written to `dist/`.
Use `docker compose down` to stop/remove containers. `docker compose down -v` also deletes
the named `node_modules` volume; only use it when intentionally clearing dependencies.

## Native Anki

This container setup runs Node/Vitest and Chromium browser tests against generated card
templates. It does not launch Anki Desktop or Anki's own mediasrv E2E harness. Native Anki
reviewer integration must be tested separately before claiming full Anki compatibility.
