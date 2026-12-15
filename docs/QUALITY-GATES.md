# Static quality gates

The repository runs static analysis before its existing automated test pipeline. The checks are non-mutating: CI never runs autofix and does not rewrite application files.

## Checks

| Tool | Scope | Purpose |

| --- | --- | --- |

| ESLint | JavaScript source, scripts and tests | Undefined names, unused variables and common correctness issues |

| Stylelint | `styling.css` | CSS syntax, unknown properties/values and duplicate declarations |

| HTML-Validate | Anki source templates and HTML fixtures | Markup structure and HTML rules |

| Hadolint | `Dockerfile` | Dockerfile best practices |

| actionlint | `.github/workflows/` | Workflow syntax, expressions, contexts and shell integration |

| markdownlint-cli2 | Root README and `docs/**/*.md` | Markdown structure and consistency |

| Prettier | Quality-tool configuration and package manifest | Consistent formatting for configuration files |

## Anki-specific policy

The CSS rules are correctness-focused. The current Anki stylesheet uses deliberate repeated selectors, cascade overrides and `!important` declarations. Stylelint rules that reject duplicate selectors or descending specificity are therefore disabled; the checker still validates CSS syntax, properties, values, units and duplicate declarations within a single rule.

HTML validation is limited to source templates and fixtures. Anki fields such as `{{Front}}` and `{{Back}}` are retained as template placeholders. Generated `dist/` HTML is exercised through the existing Chromium browser smoke tests.

## Runtime requirement

Use Node.js 22.16.0 or newer for local installation and linting. This satisfies HTML-Validate 11 and ESLint 10; Stylelint is pinned to the compatible 17.x line so the current Playwright image does not need the newer Node 22.22.2 runtime required by Stylelint 18.

## Run locally

From the project source directory:

```bash

cd oxford_appearance_audio_v2
npm install
npm run lint

```

Check formatting of quality-tool configuration:

```bash

npm run format:check

```

Run the full verification pipeline:

```bash

docker compose --profile verify run --rm verify

```

Hadolint and actionlint also run as dedicated GitHub Actions steps.

## CI policy

- ESLint warnings fail the job via `--max-warnings=0`.

- Static-analysis errors fail the verification job.

- Hadolint uses the warning threshold.

- No static checker runs in autofix mode.

- Formatting or CSS cleanup should be proposed separately and reviewed as a behavior-preserving change.
