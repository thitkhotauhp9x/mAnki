# Project Decision Record — Anki Card Contract and Scope Guardrails

**Status:** Active project guardrail  
**Created:** 2026-12-17  
**Applies to:** mAnki planning, data pipelines, Anki schema, card templates, exports, and sync work  
**Source of truth:** `docs/OXFORD-ANKI-NOTE-SCHEMA.md`, `docs/OXFORD-ANKI-TAG-NORMALIZATION.md`, and the existing `docs/ANKI-USER-GUIDE.md`

## 1. Why this record exists

During planning on 2026-12-17, the project direction was summarized incorrectly as an English-only card redesign. The response also conflated the existing 508-note `Front / Back` deck with the newer Oxford vocabulary Note Type schema.

This was a planning/documentation failure: the repository already contained the authoritative card schema and tag contract, but those documents were not consulted before proposing a new plan.

This record makes the existing documents mandatory inputs to future planning and implementation. It does not replace or silently rewrite those specifications.

## 2. Mandatory source-of-truth documents

Before proposing or implementing any change to notes, cards, fields, templates, tags, import, or sync, read:

1. `docs/OXFORD-ANKI-NOTE-SCHEMA.md` — field order, source mapping, card boundary, compatibility and acceptance criteria.
2. `docs/OXFORD-ANKI-TAG-NORMALIZATION.md` — Topic/Category/CEFR tag contract and collision handling.
3. `docs/ANKI-USER-GUIDE.md` — existing 508-note Front/Back deck and operational import/template instructions.

If a proposed change conflicts with these documents, stop and record the conflict. Do not invent a replacement schema or infer fields from memory.

## 3. Keep the two Anki products distinct

### 3.1 Existing 508-note deck

The existing deck uses the two-field `Front` / `Back` Note Type and its established HTML templates and Styling. Its Back includes Vietnamese meaning and the existing group/category content as documented in `ANKI-USER-GUIDE.md`.

- Preserve its data, Note Type, templates and behavior unless a separately approved change explicitly targets it.
- Do not bulk re-import or modify the existing 508 notes as a side effect of work on the Oxford vocabulary pipeline.

### 3.2 Oxford vocabulary Note Type

The newer schema is a separate Note Type: `mAnki — Oxford Vocabulary`.

Its field order is intentional and must be preserved:

1. `SourceRowID` — first field; stable identity and safe duplicate matching.
2. `Word`
3. `PartOfSpeech`
4. `PartOfSpeechStatus`
5. `CEFR`
6. `Meaning`
7. `Example`
8. `AudioUKMP3`
9. `AudioUKOGG`
10. `AudioUSMP3`
11. `AudioUSOGG`
12. `AudioUKStatus`
13. `AudioUSStatus`
14. `Topic`
15. `Category`
16. `WordList`
17. `SublistID`
18. `WordListURL`
19. `SourceURL`

The import-only `Tags` column is not a Note field. Tags are generated from Topic, Category and CEFR according to the M3.3 rules. Original Topic and Category values remain unchanged.

The initial card design is one forward vocabulary-review Card:
- Front: Word, pronunciation controls, and concise PartOfSpeech / CEFR context.
- Back: Meaning only when a verified value is supplied; otherwise show the documented contextual metadata and source link without fabricating a definition.
- A reverse card remains out of scope until a reliable meaning/definition field exists.

The detailed schema document remains authoritative if this summary and that document ever differ.

## 4. Language and translation scope decision

The current project direction is to stop developing the English-to-Vietnamese machine-translation pipeline and stop generating new Vietnamese translations as part of the Oxford corpus workflow.

This does **not** authorize:
- deleting existing Vietnamese meanings or translation artifacts;
- changing the existing 508-note deck;
- removing the reserved `Meaning` field from the Oxford schema;
- fabricating English definitions or examples;
- silently switching to an English-only redesign of the existing cards.

The source dictionary enrichment work may provide verified English definitions and examples. Their storage and display must follow the approved Oxford schema and must not overwrite legacy Vietnamese content.

## 5. Required planning and implementation checklist

Every task affecting Anki data or card behavior must explicitly verify:

- [ ] Which product is in scope: existing 508-note deck, Oxford vocabulary Note Type, or both?
- [ ] Have all three source-of-truth documents in Section 2 been reviewed?
- [ ] Are field names and field order unchanged, especially `SourceRowID` as field 1?
- [ ] Are Note fields distinguished from the special import-only `Tags` column?
- [ ] Are Topic, Category and CEFR tags generated under the existing deterministic normalization rules?
- [ ] Are missing POS, Meaning, Example and audio values preserved as missing rather than inferred?
- [ ] Are duplicate source rows and distinct senses preserved? Do not deduplicate by Word or SourceURL.
- [ ] Are the existing 508 notes, their Front/Back Note Type and templates protected?
- [ ] Are source data and prior translation artifacts preserved without destructive overwrite?
- [ ] Do tests cover schema mapping, import identity, tags, templates and backward compatibility?
- [ ] Does the PR describe exactly which documents, fields, templates and datasets change?

A task must not be marked ready for implementation until the applicable checklist items are answered.

## 6. Change-control rules

1. Documentation precedes implementation when a change affects the card contract.
2. Any field addition, removal, rename, reorder, or card-face change requires an explicit schema decision and version update in the authoritative schema document.
3. Any change to tag namespaces or normalization requires an update to the tag specification and its tests.
4. Existing production data must be preserved; use additive outputs and migration plans rather than in-place destructive changes.
5. Keep tests outside `src`, consistent with the project testing-layout decision.
6. Do not merge, close, or delete existing PRs/branches without explicit authorization.
7. Distinguish CI passing from semantic/data acceptance. A green CI run does not prove the deck content or Anki import is correct.

## 7. Acceptance criteria for this guardrail

| KPI | Target | Evidence |
|---|---:|---|
| Specification review | 100% of Anki/card tasks cite the applicable source docs before implementation | PR/task checklist |
| Schema fidelity | 100% preservation of the approved field names and order unless explicitly versioned | Schema diff and mapping tests |
| Legacy protection | No unintended changes to the 508-note deck or its templates | Changed-file review and regression tests |
| Data safety | No destructive overwrite or inferred missing source values | Migration/output audit |

## 8. Related documents

- [Oxford Anki Note Schema](OXFORD-ANKI-NOTE-SCHEMA.md)
- [Oxford Anki Tag Normalization](OXFORD-ANKI-TAG-NORMALIZATION.md)
- [Anki Desktop User Guide](ANKI-USER-GUIDE.md)
- [Documentation index](README.md)
