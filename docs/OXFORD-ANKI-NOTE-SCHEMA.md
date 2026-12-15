# M3.2 — Oxford Vocabulary Anki Note Schema

**Status:** Design baseline v1.0.0  
**Target Note Type:** `mAnki — Oxford Vocabulary`  
**Scope:** Schema and field mapping only. No Anki collection is modified and no CSV import is performed in M3.2.

## 1. Design decisions

1. Create a new Note Type; do not alter the existing `Front / Back` Note Type or the 508 existing Notes.
2. Use `SourceRowID` as the **first Anki field**. Anki import duplicate matching is based on the first field by default; using the stable source ID prevents distinct senses/list placements from collapsing merely because `Word` or `word_url` repeats.
3. Keep `Word`, `Topic`, and `Category` as independent Note fields.
4. Generate Anki tags in the special import column `Tags`; `Tags` is not a Note field.
5. Preserve the source values and provenance. Do not deduplicate by `word_url`.
6. The extraction does not contain definitions or example sentences. `Meaning` and `Example` are reserved enrichment fields and must remain empty until supported source content is supplied.
7. Retain raw audio URLs in fields. Audio rendering / local media packaging is a later template and import concern; a remote URL is not an Anki `[sound:filename]` reference.

## 2. Note fields and source mapping

Field order is intentional. `SourceRowID` must remain first for safe import matching.

| Order | Anki field | Source field | Required | Notes |
|---:|---|---|---|---|
| 1 | `SourceRowID` | `source_row_id` | Yes | Stable unique identity; hidden from card face |
| 2 | `Word` | `word` | Yes | Vocabulary headword |
| 3 | `PartOfSpeech` | `part_of_speech` | No | Null when absent |
| 4 | `PartOfSpeechStatus` | `part_of_speech_status` | Yes | `provided` / `not_provided_in_wordlist` |
| 5 | `CEFR` | `cefr_level` | Yes | A1–C2 |
| 6 | `Meaning` | — | No | Reserved; source has no definition |
| 7 | `Example` | — | No | Reserved; source has no example |
| 8 | `AudioUKMP3` | `audio_uk_mp3` | No | Raw URL or empty |
| 9 | `AudioUKOGG` | `audio_uk_ogg` | No | Raw URL or empty |
| 10 | `AudioUSMP3` | `audio_us_mp3` | No | Raw URL or empty |
| 11 | `AudioUSOGG` | `audio_us_ogg` | No | Raw URL or empty |
| 12 | `AudioUKStatus` | `audio_uk_status` | Yes | Source status |
| 13 | `AudioUSStatus` | `audio_us_status` | Yes | Source status |
| 14 | `Topic` | `topic` | Yes | Original display value |
| 15 | `Category` | `category` | Yes | Original display value |
| 16 | `WordList` | `word_list` | Yes | Original Word List name |
| 17 | `SublistID` | `sublist_id` | Yes | Source sublist identifier |
| 18 | `WordListURL` | `word_list_url` | Yes | Provenance |
| 19 | `SourceURL` | `word_url` | Yes | Oxford dictionary entry URL |

### Import-only column

| Column | Value |
|---|---|
| `Tags` | Generated from Topic, Category and CEFR under M3.3 rules; not mapped to a Note field |

Example tag set:

```text
Topic::Food_and_drink Category::Types_of_restaurant CEFR::B1
```

Tag normalization must be deterministic and collision-aware. The original Topic/Category strings remain unchanged in their fields. M3.3 must specify how punctuation, repeated whitespace, Unicode, and Anki hierarchy separators are handled.

## 3. Card design boundary

M3.2 defines one Note Type with one initial Card template (forward vocabulary review). The data source currently supports:
- Front: `Word`, pronunciation controls, and concise `PartOfSpeech` / `CEFR` context.
- Back: `Meaning` only when a verified value is later supplied; otherwise show Topic, Category, Word List, and source link without fabricating a definition.

A reverse card is **out of scope** until a reliable meaning/definition field exists. The 30,731-row extraction by itself is not sufficient to create a meaningful definition-recall card.

## 4. Compatibility and safety

- New Note Type: `mAnki — Oxford Vocabulary`.
- Existing Note Type `Front / Back`: unchanged.
- Existing 508 Notes: unchanged; no bulk update or re-import.
- Record identity: `SourceRowID`, not `Word` and not `SourceURL`.
- Duplicate `word_url`: valid; retain every source row.
- Missing POS: retain null and status; do not infer.
- Missing audio: retain empty URL and source status.
- Missing Meaning/Example: empty; do not synthesize.
- Tests and fixtures remain outside `src`.

## 5. Acceptance criteria

| KPI | Acceptance criterion | Evidence |
|---|---|---|
| Schema completeness | Every source field has an explicit mapping or documented exclusion | This mapping table + JSON Schema |
| Identity safety | `SourceRowID` first, non-empty and unique for all 30,731 rows | M3.1 validation report; import preview in M3.5 |
| Data fidelity | No source values rewritten; nulls remain empty in Anki import | Converter tests in M3.4 |
| Backward compatibility | No changes to the existing 508 Notes / `Front / Back` Note Type | Separate Note Type and isolated test profile |
| Import readiness | CSV header/order and special `Tags` column validated against Anki import | M3.4/M3.5 |

## 6. Explicit non-goals

- No definition/example generation.
- No audio downloading or media conversion.
- No modification of the 508-note deck.
- No import into the user's live Anki collection.
- No assumptions that Anki tags are card-level; Anki tags belong to Notes and are shared by their Cards.

## 7. Versioning

Schema version: `1.0.0`. Breaking field rename/removal or identity changes require a major version; additive optional fields require a minor version; clarifications that do not change the contract require a patch version.
