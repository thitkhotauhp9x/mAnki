# Test coverage reports

mAnki has two test suites with separate coverage reports. CI keeps machine-readable
coverage files and publishes a readable summary in the GitHub Actions run.

## JavaScript: Vitest + V8

Run locally from the repository root:

```bash
cd oxford_appearance_audio_v2
npm ci
npm run test:coverage
```

Open `oxford_appearance_audio_v2/coverage/index.html` in a browser. The report
shows coverage by source file and line. The existing CI workflow also writes
statements, branches, functions, and lines into the run's **Summary** tab.
Download the `manki-ci-results` artifact to inspect the complete HTML report.

## Python: pytest-cov

Run locally from the repository root:

```bash
cd tools/manki_translation
python -m pip install -e '.[test]'
python -m pytest \
  --cov=manki_translation \
  --cov-branch \
  --cov-report=term-missing \
  --cov-report=html:coverage/html
```

Open `tools/manki_translation/coverage/html/index.html` in a browser. The report
includes line-level and branch-level coverage. In GitHub Actions, the workflow
shows line/branch totals in the **Summary** tab and uploads the detailed report
as the `manki-translation-coverage` artifact.

## Viewing an artifact

1. Open the relevant GitHub Actions run.
2. Read the coverage table in the **Summary** tab.
3. Under **Artifacts**, download the matching coverage artifact and extract it.
4. Open `index.html` (Vitest) or `html/index.html` (pytest) in a browser.

The reports are retained as workflow artifacts for 14 days. They are not
published as public GitHub Pages sites.
