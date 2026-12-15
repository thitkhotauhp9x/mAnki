# Docker environment

This guide is stored in `docs/oxford_appearance_audio_v2/`. Run every command below from the project source directory at `oxford_appearance_audio_v2/`:

```bash
cd oxford_appearance_audio_v2
```

## Architecture

- `Dockerfile`: official Playwright image with Node.js, Chromium dependencies, and project npm packages.
- `compose.yaml`: task-oriented services using Compose profiles.
- `unit`: Vitest.
- `legacy`: offline Node.js regression suite.
- `coverage`: Vitest V8 coverage reports.
- `build`: generates Anki Front/Back templates and CSS.
- `browser-e2e`: runs Playwright against built templates and local WAV fixtures.
- `verify`: coverage-gated end-to-end project verification.
- `dev`: interactive shell.

## First run

```bash
docker compose build
docker compose --profile verify run --rm verify
```

## Individual commands

```bash
docker compose --profile test run --rm unit
docker compose --profile test run --rm legacy
docker compose --profile coverage run --rm coverage
docker compose --profile build run --rm build
docker compose --profile e2e run --rm browser-e2e
docker compose --profile dev run --rm dev
```

## Notes

- The first build requires registry access to pull the Playwright image and install npm dependencies.
- `node_modules` and npm cache are stored in named Docker volumes.
- `coverage/` and `dist/` are bind-mounted to the host for inspection.
- Browser tests replace remote audio URLs with a deterministic local WAV fixture.
- This does not run the native Anki Desktop application. Native Anki E2E remains separate.
- Do not run `docker compose down -v` unless you intend to delete dependency/cache volumes.
