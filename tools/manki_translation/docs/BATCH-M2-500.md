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
