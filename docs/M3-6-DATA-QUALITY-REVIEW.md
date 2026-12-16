# M3.6 — Data Quality & Translation Review

**Status:** Implementation in progress  
**Scope:** Read-only validation and reproducible human-review sampling.

## Quality boundaries

- Source identity is `source_row_id`; missing or duplicate IDs fail validation.
- Required source fields and CEFR values are checked. Missing POS is reported as
  a source-data warning and is never inferred.
- Translated rows must preserve source fields and carry valid status, meaning,
  source-context hash and token-usage metadata.
- Partial translation is reported separately from structural corruption.
- The audit does not modify source or translated JSON.
- Structural validity is not evidence of linguistic correctness.

## Human review

The review sample prioritizes `needs_review` and then round-robins
`translated_unreviewed` rows across Topic/Category strata using a fixed seed.
The sample is deterministic for identical inputs.

Semantic Completion requires every translated row to be explicitly reviewed
and no remaining `needs_review` rows. Human review is mandatory; schema and
metadata checks cannot certify translation accuracy.

## GitHub Actions

- Pull requests and pushes run the Python test suite.
- Manual dispatch downloads the source and translated artifacts by run ID,
  performs the non-mutating audit, and uploads:
  - `data-quality-report.json`
  - `translation-review-sample.json`

This workflow never invokes the translation API and does not start a
full-corpus translation.
