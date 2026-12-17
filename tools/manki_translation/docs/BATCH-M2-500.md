# OpenAI Batch API – M2 (500 records)

This workflow translates exactly 500 not-yet-translated source rows. It uses
only the existing Word, Topic, Category, POS and CEFR context. It does not
scrape dictionaries, mutate the source corpus, or import into Anki.

## Two-step operation

1. Run the GitHub Actions workflow **mAnki Translation Batch M2 (500 records)**
   with action `submit`. It selects 500 untranslated rows, creates JSONL,
   submits one OpenAI Batch, and saves the returned Batch ID in the manifest.
2. When that Batch is complete, run the workflow again with action `collect`
   and the previous run ID in `manifest_run_id`. The collector restores the checkpoint and journal from that run. This retrieves the existing
   Batch by ID; it does not submit a replacement Batch.

If collection is interrupted, run `collect` again using the latest run ID that
contains the manifest and journal. The collector replays the durable journal,
then skips already persisted translations. Each valid output row is appended
and fsynced to the journal, then atomically persisted to the cumulative
checkpoint before the next output row is processed. The source file is never
modified. Failed or missing rows are reported and remain eligible for a later
retry; successful rows are not translated again.

## Safety

- Manual workflow only; no Batch API calls occur in ordinary CI.
- Exactly 500 unique source IDs are selected.
- Existing non-empty Vietnamese meanings are skipped.
- Batch ID is persisted and reused for collection.
- Source fields and context hashes are checked before persistence.
- The original checkpoint is updated only during explicit collection.
- Never commit API credentials or run a real paid Batch as part of unit tests.

## Run Batch locally with Docker

The Batch container writes only to mounted host directories. Results do not
remain trapped in the container and are not lost when it is removed.

From the repository root:

```bash
cp tools/manki_translation/.env.example tools/manki_translation/.env
# Edit tools/manki_translation/.env and set OPENAI_API_KEY and AI_MODEL.

mkdir -p data/source data/checkpoints artifacts/m2
# Place the immutable source artifact at data/source/vocabulary.json.
# Ensure data/checkpoints/translation-state.json is the intended checkpoint.

docker compose -f tools/manki_translation/compose.batch.yaml build
```

Submit one 500-record Batch:

```bash
docker compose -f tools/manki_translation/compose.batch.yaml run --rm batch submit \
  --source /data/source/vocabulary.json \
  --checkpoint /data/checkpoints/translation-state.json \
  --manifest /data/artifacts/m2/m2-manifest.json \
  --input-jsonl /data/artifacts/m2/m2-input.jsonl
```

After the Batch completes, collect its results:

```bash
docker compose -f tools/manki_translation/compose.batch.yaml run --rm batch collect \
  --source /data/source/vocabulary.json \
  --checkpoint /data/checkpoints/translation-state.json \
  --manifest /data/artifacts/m2/m2-manifest.json \
  --journal /data/artifacts/m2/m2-journal.jsonl
```

Host-side output locations:

- `data/checkpoints/translation-state.json`: cumulative translation checkpoint.
- `artifacts/m2/m2-manifest.json`: Batch ID and collection progress.
- `artifacts/m2/m2-input.jsonl`: submitted requests.
- `artifacts/m2/m2-journal.jsonl`: durable per-row collection journal.
- `artifacts/m2/m2-errors.jsonl`: API-reported row errors, when present.

The `data/source` mount is read-only. Do not remove or replace the checkpoint,
manifest, or journal when resuming an existing Batch. Keep the real `.env`
outside version control.
