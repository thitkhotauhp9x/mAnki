# mAnki Translation Pipeline

Initial implementation baseline for M3.4. The package is deliberately separate
from the legacy 508-note Appearance Audio deck.

## Current scope: M3.4.1

- Typed source-row and Oxford-sense contracts (Pydantic).
- Conservative Oxford HTML parser.
- Definitions are extracted only when the dictionary entry POS exactly matches
  the source Word List POS.
- Missing POS is reported; it is never inferred.
- All matching senses are retained separately.
- Example sentences are extracted only when present in the same sense.
- Resumable JSONL extraction keyed by `source_row_id`; all senses for a source row are stored in one record.
- Recovery of an unterminated final JSONL write; corrupted interior records stop the run rather than being skipped.
- Oxford host/path allow-list before HTTP requests.

The selectors are covered by synthetic fixtures. Before processing the complete
dataset, run a live Oxford smoke test and inspect the returned DOM because the
publisher may change its markup.

## Install

From this directory:

```bash
python -m pip install -e '.[test]'
```

## Extract

```bash
manki-translation extract \
  --input-csv ../../data/oxford-vocabulary/vocabulary.csv \
  --output-jsonl build/oxford-senses.jsonl \
  --report build/extraction-report.json \
  --limit 50
```

Omit `--limit` to process all input rows. The JSONL file is append-only and
used as a checkpoint. Preserve it to resume; remove it only when intentionally
starting a fresh extraction.

## Test

```bash
pytest
```

## Planned next stages

- M3.4.2: OpenAI SDK provider adapter, structured translation output and
  optional API-key configuration.
- M3.4.3: semantic/data validation and review states.
- M3.4.4: Anki CSV generation, M3.3 tags and confirmed card contract.
- M3.4.5: end-to-end integration tests and GitHub Actions workflow.

No live Anki collection is modified. The legacy 508-note CSV and templates are
not changed by this package.
