# M3.7 — Full-corpus translation

- Downloads the immutable Oxford source artifact by run ID and verifies exactly 30,731 rows with unique IDs.
- Splits the corpus into 16 deterministic shards (2,000 rows each; final shard smaller), with at most four concurrent jobs.
- Each shard writes to its own output and append-only journal, with atomic checkpoints every 25 processed rows.
- An optional prior run ID restores completed shard rows. Re-running the same shard skips rows already translated for the same source-context hash.
- Failed rows are retried once when enabled. `needs_review` is a completed automatic translation state and never blocks translation.
- Merge restores source order and audits duplicate IDs, missing shards, pending rows, failed rows, preserved source fields and translation metadata.
- `translation_completion` measures automated coverage; `semantic_completion` remains a later human-validation metric. The review sample is optional evidence only.

The source artifact is read-only; no live Anki collection is modified. Shard and final artifacts are retained for 30 days. The workflow is manually triggered and never runs automatically on a pull request.

## Global translation threshold

The manual workflow accepts `max_words`, a limit across the entire 30,731-row
corpus—not a per-shard limit.

- `2`: select at most two rows that still need translation.
- `500`: select at most 500 untranslated rows across all 16 shards.
- `0`: no limit; process every eligible untranslated row (backward-compatible default).

Before starting the workers, a planning job loads the immutable source corpus
and, when resuming, all available shard checkpoints. It excludes rows whose
translation status and source-context hash prove that the current translation
is still valid. It then selects eligible rows in source order and assigns their
IDs to the appropriate shards. Workers receive exact row-ID lists, so the
global threshold cannot multiply by the number of parallel shards.

The audit artifact records the configured limit, eligible untranslated count,
selected count, selected pending/failed counts, and remaining unselected count.
A deliberately capped run can succeed when every selected row is completed,
while `translation_completion` remains false until the entire corpus is done.
Use the resulting run ID as `resume_run_id` to continue with the remaining rows.
