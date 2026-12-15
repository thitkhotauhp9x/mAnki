# Oxford Topic Catalog Toolkit

M1 extractor for Oxford Learner's Dictionaries Topic Word Lists.

## Run with Docker Compose (recommended)

From the repository root:

```zsh
docker compose -f tools/oxford-topic-catalog/compose.yaml build
docker compose -f tools/oxford-topic-catalog/compose.yaml run --rm oxford-catalog
```

Check extracted Word List URLs (rate-limited; may take several minutes):

```zsh
docker compose -f tools/oxford-topic-catalog/compose.yaml run --rm oxford-catalog --check-links
```

The output is written to `data/oxford-topics/` on the host.

## Run locally with Python

```zsh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tools/oxford-topic-catalog/requirements.txt
python tools/oxford-topic-catalog/build_catalog.py
```

Optional URL checks:

```zsh
python tools/oxford-topic-catalog/build_catalog.py --check-links
```

## Outputs

- `data/oxford-topics/oxford_topic_wordlists.json`
- `data/oxford-topics/oxford_topic_wordlists.csv` (UTF-8-SIG)
- `data/oxford-topics/oxford_topic_catalog_report.json`

The extractor copies Word List URLs directly from Oxford anchor `href` values containing `sublist=`; it does not synthesize links from labels. Category is currently `null` and intentionally deferred until its DOM mapping is verified. The report records observed Topic and Word List counts, missing IDs, duplicate URLs, and link-check status.

Parser tests run in GitHub Actions on pull requests and pushes affecting this toolkit. They can also be run locally:

```zsh
python -m pip install -r tools/oxford-topic-catalog/requirements.txt
python -m unittest discover -s tools/oxford-topic-catalog/tests -v
```

This toolkit does not modify the existing Appearance deck/CSV. Review the generated catalog before mapping it to Anki note fields.

Source: https://www.oxfordlearnersdictionaries.com/topic/
