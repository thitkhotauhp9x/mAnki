# Oxford Topic Catalog Toolkit

M1 extractor for Oxford Learner's Dictionaries Topic Word Lists.

## Run from repository root

```zsh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tools/oxford-topic-catalog/requirements.txt
python tools/oxford-topic-catalog/build_catalog.py
```

Optional URL reachability checks (one request per URL, rate-limited):

```zsh
python tools/oxford-topic-catalog/build_catalog.py --check-links
```

Outputs are written to `data/oxford-topics/`:
- `oxford_topic_wordlists.json`
- `oxford_topic_wordlists.csv` (UTF-8-SIG)
- `oxford_topic_catalog_report.json`

The extractor copies Word List URLs directly from Oxford anchor `href` values containing `sublist=`; it does not synthesize links from labels. Category is currently recorded as null and is intentionally deferred until its DOM mapping is verified. The report records observed Topic and Word List counts, missing IDs, duplicate URLs, and link-check status.

This toolkit does not modify the existing Appearance deck/CSV. Review the generated catalog before mapping it to Anki note fields.

Source: https://www.oxfordlearnersdictionaries.com/topic/
