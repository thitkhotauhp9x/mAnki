# mAnki TiDB importer

## Requirements

- Python 3.12+
- TiDB database with migrations `001_create_corpus_schema.sql` and `002_add_canonical_priority.sql` applied
- A dedicated import database account (do not reuse the read-only connectivity account)
- The immutable source artifact and full-corpus translation artifacts

## Install

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
```

## Preflight without a database

```bash
manki-tidb-import --dry-run \
  --source /path/to/vocabulary.json \
  --translation 49744958866=/path/to/run-49744958866/vocabulary_translated.json \
  --translation 49985143777=/path/to/run-49985143777/vocabulary_translated.json \
  --translation 49989699462=/path/to/run-49989699462/vocabulary_translated.json
```

The preflight validates the full source ID set, duplicate IDs, source-field equality, translation context hashes, accepted translation statuses, and conflicting versions. It does not import data or connect to TiDB.

Expected recovery preflight for the currently archived artifacts:

- 30,731 source rows
- 3 translation artifacts
- 13,131 unique translated source rows
- 13,181 valid translation versions across artifacts
- 11 source rows with differing translation content or metadata

## Import

Set these environment variables in the shell or CI secret store:

- `TIDB_HOST`
- `TIDB_PORT`
- `TIDB_USER`
- `TIDB_PASSWORD`
- `TIDB_DATABASE`
- Optional: `TIDB_SSL_CA` (defaults to the system CA bundle)

Then run the same command without `--dry-run`.

The importer uses verified TLS, writes source rows as insert-only records, preserves each translation run as a separate version, and maintains canonical pointers using the run priority map. Re-running the same artifacts is idempotent. Reusing a workflow run ID with a different artifact hash fails closed.

Default canonical priorities:

| Workflow run | Priority |
|---|---:|
| `49744958866` | 20 |
| `49985143777` | 30 |
| `49989699462` | 10 |

A higher priority can promote a canonical translation; a lower-priority later import cannot downgrade it. The two conflicting alternatives are both retained.

## Safety and current limitations

- The importer does not create databases, users, or tables. Apply the reviewed SQL migrations first.
- The importer does not execute automatically in GitHub Actions.
- The current workflow tests use the archived artifacts in `--dry-run` mode only; no TiDB data is written.
- Apply migrations and import using a dedicated account with the minimum required DML privileges. Keep the connectivity-check account read-only.
- Import is transaction-scoped per artifact, with source rows committed before translation artifacts. If an artifact import fails, retry after correcting the cause; previously committed artifacts remain safe to retry.
