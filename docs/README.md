# mAnki

Oxford Appearance Audio project: Anki vocabulary cards with UK/US pronunciation and playback-speed controls.

![CI](https://github.com/thitkhotauhp9x/mAnki/actions/workflows/ci.yml/badge.svg)

## Use the deck in Anki

For installation and learner-facing instructions, see the **[Anki Desktop user guide](ANKI-USER-GUIDE.md)**.

It covers:

- Building the generated Front/Back templates and Styling.
- Creating a dedicated mAnki Note Type.
- Importing the 508-note CSV with HTML enabled.
- Using UK/US audio and playback-speed controls.
- Syncing the collection to AnkiMobile / AnkiDroid.

## Project decisions and implementation guardrails

Before changing Anki fields, card templates, tags, import/export, or sync, read the [Anki Card Contract and Project Decision Record](PROJECT-DECISION-RECORD-ANKI-CARD-CONTRACT.md). It records the distinction between the existing 508-note Front/Back deck and the separate Oxford vocabulary Note Type, and provides a mandatory planning checklist to prevent specification drift.

## Project

The Oxford Appearance Audio V2 implementation lives in `oxford_appearance_audio_v2/`.

- Docker / Docker Compose development environment
- Vitest + V8 coverage configuration
- Legacy regression suite
- Chromium browser smoke tests
- Generated Anki Front / Back templates
- 508-note CSV dataset

## Developer quick start

Run from the repository root:

```bash
cd oxford_appearance_audio_v2
docker compose build
docker compose --profile verify run --rm verify
```

## GitHub Actions

### Continuous integration

The `CI and Publish` workflow runs on pull requests into `main`, relevant pushes to `main`, version tags matching `v*.*.*`, and manual dispatch.

The verification job:

1. Validates the Docker Compose configuration.
2. Builds the Docker verification image.
3. Runs Vitest unit tests with V8 coverage thresholds.
4. Runs legacy Node.js regression tests.
5. Runs Chromium browser smoke tests using local audio fixtures.
6. Builds the Anki Front/Back templates and Styling CSS.

Coverage reports and generated templates are uploaded as the `manki-ci-results` artifact for 14 days.

### Container publishing

After the verification job succeeds, pushes to `main` and semantic-version tags publish to GitHub Container Registry:

```bash
docker pull ghcr.io/thitkhotauhp9x/manki:latest
```

Create and push a version tag to publish a versioned image:

```bash
git tag v2.0.1
git push origin v2.0.1
```

The workflow publishes `latest` on `main`, semantic-version tags on version releases, and a short-SHA tag. It uses the repository-scoped `GITHUB_TOKEN`; no personal access token is needed. The current image target is `linux/amd64`.

Pull requests never receive package-write permission and never publish images.

## Native Anki E2E

The separate `Anki Native E2E` workflow builds the upstream Anki source (pinned to 26.11) in an isolated Docker image and runs Anki's official Playwright + mediasrv test harness. This is distinct from the project's Chromium browser smoke tests. See the [native Anki E2E guide](ANKI-E2E.md) for local Docker Compose commands, resource requirements, and limitations.

## Code quality

Static checks for JavaScript, CSS, HTML, Dockerfile, GitHub Actions and Markdown are described in the [quality gates guide](QUALITY-GATES.md).

## Dependency updates

Dependabot checks npm dependencies in `oxford_appearance_audio_v2/` and GitHub Actions versions weekly.

Native Anki Desktop integration remains a separate verification step. See `oxford_appearance_audio_v2/DOCKER.md` for developer environment details.
