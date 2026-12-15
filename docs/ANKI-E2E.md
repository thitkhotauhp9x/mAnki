# Native Anki E2E testing

## Scope

This runner executes the upstream Anki end-to-end suite, not only the Chromium smoke tests for generated card templates.

- Upstream: [ankitects/anki](https://github.com/ankitects/anki)
- Pinned release: 26.11
- Pinned source commit: `3bd448040c3dd432134fa2e0284dd9a703b0b726`
- Test command: `just test-e2e`
- Runtime: headless Anki, mediasrv and Playwright Chromium.

The upstream harness starts a throwaway Anki profile and waits for `/_anki/readyz` before Playwright runs. The mediasrv port is not published to the host.

## Prerequisites

- Docker Desktop with Docker Compose v2.
- At least 8 GB RAM available to Docker; 12–16 GB is recommended for a source build.
- Sufficient free disk space for Rust, Python, Node dependencies and build outputs.
- Network access to GitHub and package registries.

## Run locally

From the Anki project directory:

```bash
cd oxford_appearance_audio_v2
docker compose config --quiet
docker compose --profile anki-e2e build anki-e2e
docker compose --profile anki-e2e run --rm anki-e2e
```

Build outputs are retained in the named volume `anki_e2e_build`. Reports, screenshots and traces are copied to `oxford_appearance_audio_v2/anki-e2e/artifacts/`.

Open `artifacts/e2e-report/index.html` when generated. Failed-run traces and screenshots are in `artifacts/e2e-results/`.

Do not use `docker compose down -v` unless you also intend to remove the existing app's `node_modules` cache volume.

## CI

The separate Anki Native E2E workflow runs when the harness or Compose configuration changes, and can also be started manually from GitHub Actions. It uploads the report directory even when tests fail; artifacts are retained for 14 days.

## Important distinction

The existing `npm run test:e2e` remains a browser smoke test of generated Front/Back HTML and audio-speed controls. The new service runs Anki's upstream Playwright + mediasrv suite. Passing it validates the harness and Anki runtime; it does not yet prove that mAnki's 508-note dataset imports correctly or every mAnki card renders correctly inside Anki. Those project-specific cases are a follow-up test layer.
