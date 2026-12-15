# M3.3 — Oxford Anki Tag Normalization

**Status:** Implementation baseline v1.0.0  
**Output:** Anki import-only `Tags` column  
**Module:** `oxford_appearance_audio_v2/scripts/anki-tags.cjs`  
**Tests:** `oxford_appearance_audio_v2/test-legacy/anki-tags.test.cjs`

## 1. Tag contract

Each Oxford vocabulary Note receives exactly three hierarchical tags:

- `Topic::<normalized-topic>`
- `Category::<normalized-category>`
- `CEFR::<level>`

Example:

```text
Topic::Food_drink Category::Types_of_restaurant CEFR::B1
```

`Tags` is Anki's special import column, not a Note field. Topic and Category fields retain their original source display values. Tags belong to Notes and are shared by their Cards.

## 2. Normalization rules

1. Input labels must be non-empty strings.
2. Normalize Unicode to NFC. Preserve letters, diacritics and non-Latin scripts; do not transliterate or strip accents.
3. Trim leading/trailing whitespace and collapse repeated whitespace to one space before slugging.
4. Replace punctuation, symbols, whitespace and colon characters with a single underscore.
5. Preserve Unicode letters/numbers/combining marks, underscores and hyphens.
6. Collapse repeated underscores and trim leading/trailing underscores or hyphens.
7. Reject labels that become empty after normalization. Do not silently invent an `Unknown` tag.
8. Keep namespace prefixes fixed and case-sensitive: `Topic`, `Category`, `CEFR`.
9. CEFR is restricted to `A1`, `A2`, `B1`, `B2`, `C1`, `C2`; surrounding whitespace and letter case are normalized for the tag only.

The `::` hierarchy separator is introduced only by the generator. Any colon in a source label is converted to an underscore, so source text cannot create an extra Anki hierarchy level.

## 3. Collision policy

The complete source dataset must be scanned before tags are generated:

- Labels equivalent after NFC, trimming and whitespace collapsing share one canonical label and one segment.
- If two distinct canonical labels produce the same segment, append `--` and the first eight lowercase hexadecimal characters of the SHA-256 hash of the canonical UTF-8 label to **each** colliding segment.
- The suffix is deterministic and independent of input row order.
- Topic and Category collision maps are built separately because their namespace prefixes are distinct.
- Do not resolve collisions by dropping records, changing source fields, or relying on row order.

Build the maps once from all records with `buildTagMaps(records)`, then call `createAnkiTags(record, maps)`. Do not build maps one row at a time: doing so would miss collisions elsewhere in the dataset.

## 4. API

```js
const { buildTagMaps, createAnkiTags } = require("./scripts/anki-tags.cjs");

const maps = buildTagMaps(records);
const tags = createAnkiTags(records[0], maps);
```

The record shape expected by this helper is `{ topic, category, cefr }`. The helper does not mutate the record or its source fields.

## 5. Safety boundaries

- No changes to the existing 508 Notes or the `Front / Back` Note Type.
- No import into a live Anki collection.
- No modification of the 30,731 source rows.
- No inference for missing POS, Meaning, Example, Topic, Category or CEFR.
- Tests remain outside `src`.
- M3.3 defines and tests tag generation; M3.4 will integrate it into the full source-to-Anki converter.

## 6. Acceptance criteria

| KPI | Target | Evidence |
| --- | --- | --- |
| Determinism | Same canonical input always yields the same tag, regardless of row order | Collision unit tests |
| Fidelity | Original Topic/Category values remain untouched | Pure-function API and unit tests |
| Hierarchy safety | Generated source segments never contain `::` | Punctuation and separator tests |
| Collision safety | Distinct labels with the same slug receive distinct stable suffixes | Collision tests |
| Regression safety | No changes to `src`, existing Note Type or 508-note dataset | PR changed-file review |

## 7. Validation

Run from `oxford_appearance_audio_v2/`:

```bash
node --test test-legacy/anki-tags.test.cjs
npm run test:legacy
npm run lint
```
