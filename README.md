# mAnki

Oxford Appearance Audio project: Anki vocabulary cards with UK/US pronunciation and playback-speed controls.

## Project

The Oxford Appearance Audio V2 implementation lives in `oxford_appearance_audio_v2/`.

- Docker / Docker Compose development environment
- Vitest + V8 coverage configuration
- Legacy regression suite
- Chromium browser smoke tests
- Generated Anki Front / Back templates
- 508-note CSV dataset

## Quick start

```bash
cd oxford_appearance_audio_v2
docker compose build
docker compose --profile verify run --rm verify
```

Native Anki Desktop integration remains a separate verification step. See `oxford_appearance_audio_v2/DOCKER.md` for details.
