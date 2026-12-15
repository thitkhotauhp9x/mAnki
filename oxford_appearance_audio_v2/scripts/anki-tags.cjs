/**
 * Deterministic Anki tag generation for Oxford vocabulary records.
 *
 * Build maps from the complete source dataset before generating per-record tags.
 * This makes slug collisions deterministic across the dataset, not just a row.
 */
"use strict";

const { createHash } = require("node:crypto");

const CEFR_LEVELS = new Set(["A1", "A2", "B1", "B2", "C1", "C2"]);

function canonicalizeLabel(value, fieldName) {
  if (typeof value !== "string") {
    throw new TypeError(`${fieldName} must be a string`);
  }

  const canonical = value.normalize("NFC").trim().replace(/\s+/gu, " ");
  if (!canonical) {
    throw new TypeError(`${fieldName} must not be empty`);
  }
  return canonical;
}

function toTagSegment(value, fieldName = "label") {
  const canonical = canonicalizeLabel(value, fieldName);
  const segment = canonical
    .replace(/[^\p{L}\p{N}\p{M}_-]+/gu, "_")
    .replace(/_+/gu, "_")
    .replace(/^[_-]+|[_-]+$/gu, "");

  if (!segment) {
    throw new TypeError(`${fieldName} must contain at least one letter or number`);
  }
  return segment;
}

function hashLabel(value) {
  return createHash("sha256").update(value, "utf8").digest("hex").slice(0, 8);
}

function buildTagSegmentMap(values, fieldName = "label") {
  if (!Array.isArray(values)) {
    throw new TypeError("values must be an array");
  }

  const labels = [...new Set(values.map((value) => canonicalizeLabel(value, fieldName)))];
  const groups = new Map();

  for (const label of labels) {
    const segment = toTagSegment(label, fieldName);
    const group = groups.get(segment) ?? [];
    group.push(label);
    groups.set(segment, group);
  }

  const result = new Map();
  for (const [segment, group] of groups) {
    for (const label of group) {
      const resolved = group.length > 1
        ? `${segment}--${hashLabel(label)}`
        : segment;
      result.set(label, resolved);
    }
  }
  return result;
}

function buildTagMaps(records) {
  if (!Array.isArray(records)) {
    throw new TypeError("records must be an array");
  }

  return {
    topic: buildTagSegmentMap(records.map((record) => record.topic), "topic"),
    category: buildTagSegmentMap(records.map((record) => record.category), "category"),
  };
}

function createAnkiTags(record, maps) {
  if (!record || typeof record !== "object") {
    throw new TypeError("record must be an object");
  }
  if (!maps || !(maps.topic instanceof Map) || !(maps.category instanceof Map)) {
    throw new TypeError("maps must be created by buildTagMaps(records)");
  }

  const topic = canonicalizeLabel(record.topic, "topic");
  const category = canonicalizeLabel(record.category, "category");
  const cefr = typeof record.cefr === "string" ? record.cefr.trim().toUpperCase() : "";

  if (!CEFR_LEVELS.has(cefr)) {
    throw new TypeError("CEFR must be one of A1, A2, B1, B2, C1, or C2");
  }
  if (!maps.topic.has(topic) || !maps.category.has(category)) {
    throw new TypeError("record topic/category is missing from the prebuilt tag maps");
  }

  return [
    `Topic::${maps.topic.get(topic)}`,
    `Category::${maps.category.get(category)}`,
    `CEFR::${cefr}`,
  ].join(" ");
}

module.exports = {
  buildTagMaps,
  buildTagSegmentMap,
  canonicalizeLabel,
  createAnkiTags,
  toTagSegment,
};
