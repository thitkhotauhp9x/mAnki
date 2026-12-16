# mAnki Context-aware Translation

M3.4 translates the existing Oxford Topic Word List JSON directly. It does
**not** scrape Oxford Dictionary pages and does not require English definitions
or example sentences.

## Input and output

Input: `data/oxford-vocabulary/vocabulary.json`, with a top-level `entries`
array. Each entry is translated using:

- `word`: English word or expression
- `topic` and `category`: primary semantic context
- `part_of_speech`: grammatical context, when available
- `cefr_level`: level context, when available

All other source fields are preserved. The source file is read-only.

Output: `data/oxford-vocabulary/vocabulary_translated.json`. Added fields:

- `meaning_vi`
- `translation_status`: `translated_unreviewed`, `needs_review`, or `translation_failed`
- `translation_model`
- `translation_reviewed`
- `translation_review_reason`

The model must select the most appropriate Vietnamese meaning from the supplied
context. It must not invent English definitions or examples. Missing POS is
never inferred. If Topic, Category and available POS still leave multiple
plausible meanings, the result is marked `needs_review`.

## Install and configure

From this directory:

```bash
python -m pip install -e '.[test]'
cp .env.example .env
```

Set `OPENAI_API_KEY` and `AI_MODEL` in the local `.env`. Never commit the
real key or `.env`.

## Run

```bash
manki-translation translate \
  --input-json ../../data/oxford-vocabulary/vocabulary.json \
  --output-json ../../data/oxford-vocabulary/vocabulary_translated.json \
  --limit 20
```

Omit `--limit` to process all records. Completed records are skipped on rerun.
Failed records are retried only with `--retry-failed`. Output is atomically
saved after each row so interrupted runs can resume safely.

## Tests

```bash
pytest
```

No LangChain, Oxford scraping, Anki import, or mutation of the legacy 508-note
CSV, original vocabulary JSON, card templates, or CSS is performed.
