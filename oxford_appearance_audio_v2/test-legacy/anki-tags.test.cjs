"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const {
  buildTagMaps,
  buildTagSegmentMap,
  canonicalizeLabel,
  createAnkiTags,
  toTagSegment,
} = require("../scripts/anki-tags.cjs");

test("normalizes Unicode to NFC without stripping diacritics", () => {
  assert.equal(canonicalizeLabel("  Cafe\u0301  ", "topic"), "Café");
  assert.equal(toTagSegment("Café"), "Café");
});

test("collapses whitespace and replaces punctuation with underscores", () => {
  assert.equal(toTagSegment(" Food   & drink "), "Food_drink");
  assert.equal(toTagSegment("Types::of / restaurant"), "Types_of_restaurant");
});

test("rejects empty and non-string labels", () => {
  assert.throws(() => toTagSegment(" ::: "), TypeError);
  assert.throws(() => toTagSegment(null), TypeError);
});

test("assigns deterministic suffixes when distinct labels collide", () => {
  const first = buildTagSegmentMap(["Food/drink", "Food drink"]);
  const second = buildTagSegmentMap(["Food drink", "Food/drink"]);

  assert.equal(first.get("Food/drink"), second.get("Food/drink"));
  assert.equal(first.get("Food drink"), second.get("Food drink"));
  assert.notEqual(first.get("Food/drink"), first.get("Food drink"));
  assert.match(first.get("Food/drink"), /^Food_drink--[a-f0-9]{8}$/u);
});

test("treats repeated whitespace as the same canonical label", () => {
  const map = buildTagSegmentMap(["Food  and drink", " Food and   drink "]);
  assert.equal(map.size, 1);
  assert.equal(map.get("Food and drink"), "Food_and_drink");
});

test("creates the three hierarchical Anki tags", () => {
  const records = [
    { topic: "Food & drink", category: "Types of restaurant", cefr: "B1" },
    { topic: "Health", category: "Medicine", cefr: "A2" },
  ];
  const maps = buildTagMaps(records);

  assert.equal(
    createAnkiTags(records[0], maps),
    "Topic::Food_drink Category::Types_of_restaurant CEFR::B1",
  );
});

test("keeps namespace separation when topic and category labels are equal", () => {
  const records = [{ topic: "Health", category: "Health", cefr: "C1" }];
  assert.equal(
    createAnkiTags(records[0], buildTagMaps(records)),
    "Topic::Health Category::Health CEFR::C1",
  );
});

test("requires complete maps and a valid CEFR level", () => {
  const record = { topic: "Health", category: "Medicine", cefr: "B2" };
  assert.throws(() => createAnkiTags(record, null), TypeError);

  const maps = buildTagMaps([record]);
  assert.throws(
    () => createAnkiTags({ ...record, cefr: "B7" }, maps),
    /CEFR/u,
  );
  assert.throws(
    () => createAnkiTags({ ...record, topic: "Unknown" }, maps),
    /tag maps/u,
  );
});
