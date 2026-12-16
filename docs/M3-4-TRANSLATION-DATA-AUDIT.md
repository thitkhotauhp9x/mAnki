# M3.4 Translation Input Data Audit

**Audit date:** 2026-12-16  
**Source:** GitHub Actions artifact `oxford-vocabulary-full` (artifact ID `16929275390`), produced by the Oxford full-vocabulary extraction workflow on 2026-12-15.  
**File:** `vocabulary.json` inside the artifact ZIP.

## 1. Structural validation

| Check | Result |
| --- | ---: |
| Root object | PASS |
| Required top-level `entries` array | PASS |
| Declared `entry_count` | 30,731 |
| Actual entries | 30,731 |
| Missing `source_row_id` | 0 |
| Duplicate `source_row_id` | 0 |
| Missing `word` | 0 |
| Missing `topic` | 0 |
| Missing `category` | 0 |
| Missing `part_of_speech` | 7 |
| Missing `cefr_level` | 0 |

The source file is structurally compatible with the M3.4 translator's expected `{ "entries": [...] }` input.

## 2. Available translation context

Each entry contains these fields:

- `word`
- `topic`
- `category`
- `part_of_speech` (7 entries are null/missing)
- `cefr_level`
- `word_list` and `sublist_id` (additional context available in the source)

The dataset contains 18 distinct topics and 77 distinct categories. The current translation contract uses Topic and Category as the primary semantic context, with POS and CEFR as supporting context. `word_list` can be considered an additional refinement in a future prompt revision, but is not required to establish the initial context-aware pipeline.

No Oxford Dictionary page scraping or English-definition extraction is required for this translation scope.

## 3. Identity and duplicate handling

- All 30,731 `source_row_id` values are present and unique.
- There are 12 groups (13 extra rows) sharing the same case-insensitive `word`, POS, Topic and Category tuple. Some differences are meaningful (for example `polish` vs `Polish`); other records point to different Oxford dictionary URLs for the same expression. These include idioms and multi-link Oxford entries.
- These rows must **not** be deduplicated automatically: they have distinct source identities and may carry different Oxford word URLs.

The translator resumes by `source_row_id`, not by word text. Case, source URL and row identity are preserved; do not merge or deduplicate these records.

## 4. Audio metadata (informational)

29,084 entries contain at least one UK/US audio URL. Audio availability is not a prerequisite for translation; the separate Anki deck-generation contract determines card eligibility.

## 5. Missing POS records

The seven records with missing POS are:

| Word | Topic | Category | Word list |
| --- | --- | --- | --- |
| LOL | Communication | Phones, email and the internet | Text messages |
| buka | Food and drink | Cooking and eating | Types of restaurant |
| intruder | Politics and society | Crime and punishment | Criminals |
| colorism | Politics and society | People in society | Race |
| colorism | Politics and society | Social issues | Social justice |
| National Football League | Sport | Sports: ball and racket sports | American football |
| T-ball | Sport | Sports: ball and racket sports | Baseball |

POS must remain missing in the translated output unless a later, separately approved enrichment step is introduced. The translation model must not silently infer or write POS.

## 6. Acceptance decision

**Data Completion: PASS** — the source JSON is available in the retained GitHub Actions artifact and matches the translator's input structure.

**Semantic Completion: NOT YET VERIFIED** — no real OpenAI translation batch has been run. A 20-entry sample still requires an API key and subsequent human review of translation quality.

The original artifact and source JSON were not modified. The 32.7 MB JSON is intentionally not committed to Git in this PR.
