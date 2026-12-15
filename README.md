# mAnki

![CI](https://github.com/thitkhotauhp9x/mAnki/actions/workflows/ci.yml/badge.svg)

mAnki provides Oxford Appearance vocabulary cards with UK/US pronunciation and playback-speed controls for Anki.

## Use with Anki

**New users:** start with the [Anki Desktop installation and usage guide](docs/ANKI-USER-GUIDE.md). It explains how to build and install the card templates, import the 508-note CSV, configure audio playback, and sync to mobile.

Quick outline:

1. Build the generated templates in `oxford_appearance_audio_v2/dist/`.
2. Create a dedicated Anki Note Type with `Front` and `Back` fields.
3. Install the generated Front Template, Back Template and Styling.
4. Import `oxford_appearance_anki.csv` with HTML enabled.

## Developer documentation

Project development and CI/CD documentation is under **[docs/](docs/)**.

- [Repository overview, quick start and CI/CD](docs/README.md)
- [Oxford Appearance Audio V2 developer guide](docs/oxford_appearance_audio_v2/README.md)
- [Docker and Docker Compose guide](docs/oxford_appearance_audio_v2/DOCKER.md)
- [Docker setup report](docs/oxford_appearance_audio_v2/DOCKER-SETUP-REPORT.md)
- [SMART KPI execution report](docs/oxford_appearance_audio_v2/SMART-KPI-V2-REPORT.md)
- [Static quality gates](docs/QUALITY-GATES.md)
- [Native Anki E2E testing](docs/ANKI-E2E.md)

## Source and data

Application code, automated tests, Anki templates, Docker build files and the 508-note CSV are in `oxford_appearance_audio_v2/`.
