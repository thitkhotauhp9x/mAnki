# M3.7 — Full-corpus translation

- Downloads the immutable Oxford source artifact by run ID and verifies exactly 30,731 rows with unique IDs.
- Splits the corpus into 16 deterministic shards (2,000 rows each; final shard smaller), with at most four concurrent jobs.
- Each shard writes to its own output and append-only journal, with atomic checkpoints every 25 processed rows.
- An optional prior run ID restores completed shard rows. Re-running the same shard skips rows already translated for the same source-context hash.
- Failed rows are retried once when enabled. `needs_review` is a completed automatic translation state and never blocks translation.
- Merge restores source order and audits duplicate IDs, missing shards, pending rows, failed rows, preserved source fields and translation metadata.
- `translation_completion` measures automated coverage; `semantic_completion` remains a later human-validation metric. The review sample is optional evidence only.

The source artifact is read-only; no live Anki collection is modified. Shard and final artifacts are retained for 30 days. The workflow is manually triggered and never runs automatically on a pull request.
