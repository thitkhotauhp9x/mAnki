# Oxford Topic Catalog Toolkit

Reproducible extractor for Oxford Learner's Dictionaries topic Word Lists.

## What it does

- Discovers Topic category pages from the official Topic index.
- Extracts Word List links from actual Oxford `href` attributes containing `sublist=`.
- Preserves Topic, Category, displayed Word List name, exact URL and `sublist_id`.
- Writes JSON, CSV and a validation report.
- Optionally checks every extracted URL with a GET request.
- Never synthesizes URLs from Word List names.
- Does not modify the existing 508-note Appearance CSV.

## Requirements

Python 3.10+.

```zsh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tools/oxford-topic-catalog/requirements.txt
```

## Run from repository root

```zsh
python tools/oxford-topic-catalog/build_catalog.py
```

Check all extracted links (rate-limited and may take several minutes):

```zsh
python tools/oxford-topic-catalog/build_catalog.py --check-links
```

Custom output directory:

```zsh
python tools/oxford-topic-catalog/build_catalog.py \
  --output-dir data/oxford-topics \
  --check-links
```

## Output

- `oxford_topic_wordlists.json`: canonical structured catalog.
- `oxford_topic_wordlists.csv`: UTF-8-SIG CSV for spreadsheet workflows.
- `oxford_topic_catalog_report.json`: topic counts, duplicates, missing fields and URL checks.

## Verification statuses

- `extracted`: URL copied from an actual Oxford anchor.
- `reachable`: GET returned HTTP 2xx or 3xx.
- `unreachable`: GET failed or returned another status.
- `not_checked`: URL check was not requested.

A missing Category is recorded as null for review; it is never guessed.

## Acceptance checks

1. Expected Topic count is 18 (the report records the observed count).
2. Review Topics with zero extracted Word Lists.
3. Review duplicate URLs, missing `sublist_id`, and missing Category.
4. Review URL-check failures separately from extraction failures.
5. Do not merge this catalog into the existing Anki notes CSV until the import schema is explicitly mapped.

## Source

Oxford Learner's Dictionaries — https://www.oxfordlearnersdictionaries.com/topic/

Use a low request rate. This tool does not bypass access controls.
