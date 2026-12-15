# SMART KPI Execution Report — Oxford Appearance Audio V2

## 1. Task interpretation

Migrate the V1 audio controller project to Vitest + V8 coverage, expand regression tests,
rebuild Anki templates, and preserve the V1 source project and 508-note CSV.

## 2. SMART KPI targets

| KPI | Target | Verification |

| --- | --- | --- |

| KPI-1 | Vitest installs and runs all tests successfully | npm test |

| KPI-2 | Statements/Lines >= 90%, Branches >= 85%, Functions = 100% | Vitest V8 summary + HTML |

| KPI-3 | Regression/integration checks and template build pass | Legacy tests, Playwright, build |

| KPI-4 | CSV byte-identical, 508 rows, V1 preserved | SHA-256 + row count |

## 3. Execution results

### Completed

- Created a separate V2 project; V1 directory was not overwritten.

- Added Vitest and @vitest/coverage-v8 development dependencies (version range ^3.2.4).

- Added vitest.config.mjs with V8 provider, scoped source inclusion, text/HTML/JSON/JSON-summary
  reporters, and hard thresholds (90% statements, 90% lines, 100% functions, 85% branches).

- Added Vitest tests covering supported rates, validation, accessible button state, UK/US
  independence, hook registration, idempotence, invalid dependencies, and browser-global export.

- Retained the Node built-in test suite in test-legacy for offline regression verification.

- Built Front/Back templates and Styling successfully.

- Ran Chromium + Playwright against V2 dist: Front and Back hook path, mobile viewport,
  browser fallback; all 4 scenarios passed.

- Legacy Node regression: 12/12 passed.

- CSV rows: 508; Front/Back fields non-empty; SHA-256 matches V1 exactly:
  e031a5f1f072aa946d88843caba5a671033224c435acaa2c7df5f9cf2cfc0ccd

### Blocker

The command `npm view vitest version --fetch-timeout=20000 --fetch-retries=0` failed with
`EAI_AGAIN registry.npmjs.org`. No Vitest package exists in npm cache or global modules.
`npm test` consequently exits 127 (`vitest: not found`). Thus Vitest tests and V8 coverage were
NOT executed; no coverage percentages or HTML report are claimed. The configured thresholds
remain unverified until dependencies can be installed.

## 4. Self-acceptance

| KPI | Actual | Status | Gap / corrective action |

| --- | --- | --- | --- |

| KPI-1 | Vitest config/tests prepared; runtime unavailable | BLOCKED | Run npm install in a network-enabled environment, then npm test |

| KPI-2 | V8 coverage config prepared; no measured coverage | BLOCKED | Run npm run test:coverage; fix uncovered branches until thresholds pass |

| KPI-3 | Legacy 12/12; Playwright 4/4; build PASS | PASS | None for automated browser/build scope |

| KPI-4 | 508 rows; SHA-256 byte-identical to V1 | PASS | None |

KPI achievement rate: 2/4 PASS = 50%. Overall result: PARTIAL / NOT FULLY ACCEPTED.

## 5. Reproduction

```bash

npm install
npm test
npm run test:coverage
npm run build

```

Native Anki Desktop/AnkiMobile integration is not included in this automated verification.
