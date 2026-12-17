# Local Translation Evaluation Suite

This suite evaluates **actual local model output** against a small, versioned
English–Vietnamese gold dataset. It is separate from the package unit tests and
does not run during ordinary CI because CI runners should not download model
weights or claim semantic quality from mocked responses.

## Install

From `tools/manki_translation`:

```bash
python -m pip install -e '.[local,test]'
```

The local backend is CPU-only. The first run may download the model weights from
Hugging Face unless they are already cached.

## Run the full benchmark

```bash
python -m evaluation.run_evaluation \
  --output evaluation/reports/qwen2.5-1.5b-instruct.json
```

Run a short smoke test:

```bash
python -m evaluation.run_evaluation --limit 2 --output /tmp/manki-eval-smoke.json
```

Choose another compatible local model:

```bash
python -m evaluation.run_evaluation \
  --model Qwen/Qwen2.5-3B-Instruct \
  --output evaluation/reports/qwen2.5-3b-instruct.json
```

Exit code is 0 only when every case matches an accepted gold phrase; otherwise
it exits 1. The JSON report contains each model output, expected meanings,
semantic pass/fail, review status and per-case latency.

## What is measured

- Semantic accuracy: exact/contained match against the curated accepted phrases.
- Forbidden-meaning regression: known wrong senses are explicitly rejected.
- Polysemy: the same spelling is tested with different definitions and POS.
- Runtime: total and per-case duration.
- Review behavior: count of results marked `needs_review`.

## Dataset policy and limitations

The initial dataset is a **curated regression set**, not a statistically
representative benchmark and not an official Oxford translation dataset.
Accepted Vietnamese phrases are deliberately explicit. A valid translation
that is semantically correct but phrased differently may be scored as a false
negative; review the detailed report and update the gold set only with a
documented rationale.

Do not use this small set as proof of corpus-wide quality. Expand it by sampling
words across POS, CEFR, topics, rare words, multi-sense entries and difficult
idioms, then have the expected meanings reviewed independently.

## Release gate

For the initial pilot, require:
- 100% on the critical regression cases (including both `baa` cases).
- No forbidden meaning in any result.
- Review flags are retained and not silently converted into successful results.

The model evaluation must be run on the target machine/runtime. Mock-based
pytest tests validate only the evaluator implementation, not model quality.
