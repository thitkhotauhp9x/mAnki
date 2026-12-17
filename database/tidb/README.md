# TiDB corpus storage

## Scope

This schema is the persistent store for the mAnki 30,731-row vocabulary corpus and its Vietnamese translation history.

The migration in `migrations/001_create_corpus_schema.sql` creates empty tables only. It does not connect to TiDB, import artifacts, or alter existing data.

## Data model

- `corpus_entries`: one immutable source row per `source_row_id`. The normalized lookup columns support queries; `source_payload` preserves the complete source row.
- `translation_runs`: provenance for each full-corpus translation artifact, including its SHA-256 digest.
- `translation_versions`: every translation version, keyed by source row and originating workflow run. Conflicting translations are retained as separate versions.
- `canonical_translations`: explicit pointer to the selected translation version. This avoids overwriting alternative translations and makes the canonical-selection decision auditable.
- `corpus_import_batches`: idempotency and operational audit record for each import attempt.

## Recovery inputs identified

The GitHub Actions artifacts for these runs are still available:

| Run ID | Role | Expected valid translation rows |
| --- | --- | ---: |
| `49744958866` | Initial translation corpus | 10,731 |
| `49985143777` | Additional non-overlapping translations; canonical source for the 11 known conflicts | 50 |
| `49989699462` | Partial follow-up; 2,350 new rows and 50 overlaps, including 11 content conflicts | 2,400 |

The intended canonical corpus contains 13,131 unique translated source rows. The 11 conflicting alternatives must remain in `translation_versions`; the canonical pointer follows the previously agreed precedence: run `49985143777` over run `49989699462` for those conflicting source rows. The 2,350 non-conflicting additions from run `49989699462` remain eligible for canonical selection.

These counts are recovery targets, not evidence that data has been imported into TiDB.

## Import invariants

1. Validate exactly 30,731 unique source IDs against the immutable source artifact before writing.
2. Preserve the complete source JSON and translation JSON; do not discard unmodeled fields.
3. Treat `source_row_id` as the stable identity. Never identify a row by word text alone.
4. Keep one translation version per (`source_row_id`, `source_run_id`). A retry of the same artifact must not create duplicates.
5. Calculate artifact and row hashes from canonical UTF-8 JSON serialization.
6. Store all conflicting versions. Never silently overwrite a translation.
7. Write each artifact in a transaction or bounded transaction chunks, and record batch status only after successful commit.
8. Do not mark an import complete until row counts, hashes, missing IDs, duplicate IDs, and canonical pointers have been audited.
9. Keep the source corpus immutable. Translation imports must not update source fields.

## Rollout sequence

1. Run the migration against the intended TiDB database using a dedicated migration credential.
2. Verify all five tables and indexes exist.
3. Implement a dry-run importer and test it against the four downloaded GitHub artifacts.
4. Execute a read-only preflight against TiDB and verify the target tables are empty.
5. Import the three translation artifacts idempotently.
6. Audit the expected totals and the 11 conflict pairs before proceeding with new translations.

## Security

Use GitHub Actions secrets for credentials. Do not commit passwords, connection strings, or downloaded corpus artifacts. Use a dedicated database account with only the privileges required for the specific migration/import job; the connectivity-check account should remain read-only.
