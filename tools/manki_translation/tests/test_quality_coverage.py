"""Exercise validation, sampling, and audit edge cases in quality.py."""
from __future__ import annotations

import pytest

import manki_translation.quality as quality


def source(row_id="1", **changes):
    return {
        "source_row_id": row_id,
        "word": "bank",
        "topic": "Finance",
        "category": "Money",
        "word_list": "Core",
        "sublist_id": "core-1",
        "word_list_url": "https://example.test/list",
        "word_url": "https://example.test/bank",
        "cefr_level": "B1",
        "part_of_speech": "noun",
        "part_of_speech_status": "provided",
        **changes,
    }


def translated(row_id="1", **changes):
    return {
        **source(row_id),
        "meaning_vi": "ngân hàng",
        "translation_status": "translated_unreviewed",
        "translation_source_hash": "a" * 64,
        "translation_reviewed": False,
        "translation_usage": {
            "prompt_tokens": 2,
            "completion_tokens": 3,
            "total_tokens": 5,
            "cached_tokens": 0,
        },
        **changes,
    }


def test_payload_and_index_validation_edges():
    with pytest.raises(ValueError, match="entries array"):
        quality._get_entries({"entries": None}, "source")
    with pytest.raises(ValueError, match="objects only"):
        quality._get_entries({"entries": [source(), None]}, "source")
    indexed, errors = quality._index([
        source("1"), source(None), source("  "), source("1"),
    ])
    assert list(indexed) == ["1"]
    assert errors == ["missing-at-index:1", "missing-at-index:2", "duplicate:1"]


def test_review_sample_rejects_negative_and_handles_zero_and_missing_ids():
    with pytest.raises(ValueError, match="sample_size must be >= 0"):
        quality.build_review_sample([], -1)
    assert quality.build_review_sample([translated()], 0) == []
    rows = [
        {"source_row_id": "priority", "translation_status": "needs_review", "meaning_vi": "x"},
        translated("2", topic=None, category=None),
        {
            "translation_status": "translated_unreviewed",
            "source_row_id": "",
            "topic": "Empty",
            "category": "Empty",
        },
    ]
    sample = quality.build_review_sample(rows, 3, "seed")
    assert len(sample) == 2
    assert sample[0]["translation_status"] == "needs_review"


def test_round_robin_skips_preselected_and_empty_ids_and_stops_when_exhausted():
    strata = {
        ("a", "a"): [source("1"), source("2")],
        ("b", "b"): [source("3")],
    }
    selected = {"1": source("1")}
    quality._round_robin_review_rows(strata, selected, 5)
    assert set(selected) == {"1", "2", "3"}
    quality._round_robin_review_rows({("x", "x"): [{}]}, {}, 2)
    quality._round_robin_review_rows({}, {}, 2)


def test_source_audit_reports_count_missing_fields_cefr_and_pos():
    invalid = source(
        "1", word=" ", topic=None, category="", word_list=None,
        sublist_id=" ", word_list_url="", word_url=None,
        cefr_level="C3", part_of_speech=" ",
    )
    report = quality.audit_vocabulary(
        {"entry_count": 99, "entries": [invalid, source("2", cefr_level="")]}
    )
    assert "source_entry_count_mismatch" in report["errors"]
    assert "source_required_fields_missing" in report["errors"]
    assert "source_invalid_cefr" in report["errors"]
    assert "source_part_of_speech_missing" in report["warnings"]
    assert report["source_missing_pos_count"] == 1


def test_internal_row_inspector_handles_missing_invalid_and_failed_statuses():
    issues = quality._new_translation_issues()
    original = source()
    quality._inspect_translation_row("1", {**original}, original, issues)
    quality._inspect_translation_row(
        "2", {
            **source("2"), "topic": "changed",
            "translation_status": "unknown",
        }, source("2"), issues,
    )
    quality._inspect_translation_row(
        "3", {
            **source("3"), "translation_status": "translated_unreviewed",
            "meaning_vi": "meaning", "translation_source_hash": "hash",
            "translation_reviewed": True,
        }, source("3"), issues,
    )
    quality._inspect_translation_row(
        "4", {**source("4"), "translation_status": "translation_failed"},
        source("4"), issues,
    )
    assert issues["pending_count"] == 1
    assert issues["invalid_status"] == ["2"]
    assert issues["failed_count"] == 1


def test_internal_meaning_and_usage_inspectors_cover_all_validation_paths():
    issues = quality._new_translation_issues()
    quality._inspect_translated_meaning("1", {
        "meaning_vi": " ", "translation_reviewed": True,
    }, issues)
    quality._inspect_translated_meaning("2", {
        "meaning_vi": 12, "translation_source_hash": "hash",
        "translation_reviewed": "yes",
    }, issues)
    quality._inspect_translation_usage("3", {"translation_usage": []}, issues)
    quality._inspect_translation_usage("4", {
        "translation_usage": {"prompt_tokens": -1}
    }, issues)
    quality._inspect_translation_usage("5", {"translation_usage": None}, issues)
    assert issues["missing_meaning"] == ["1", "2"]
    assert issues["missing_hash"] == ["1"]
    assert issues["reviewed_count"] == 1
    assert issues["invalid_status"] == ["2"]
    assert issues["invalid_usage"] == ["3", "4"]


def test_audit_translation_reports_duplicate_extra_invalid_and_pending_rows():
    original = source()
    rows = [
        translated("1", topic="changed"),
        translated("1"),
        translated("unknown"),
        {**source("pending")},
        translated("failed", translation_status="translation_failed", meaning_vi=""),
        translated(
            "invalid", translation_status="not-a-status",
        ),
        translated(
            "bad-review", translation_reviewed="yes",
            translation_source_hash=None, meaning_vi=" ",
        ),
    ]
    report = quality.audit_vocabulary(
        {"entries": [
            original, source("pending"), source("failed"),
            source("invalid"), source("bad-review"),
        ]},
        {"entries": rows},
        review_sample_size=2,
    )
    assert "translated_identity_errors" in report["errors"]
    assert "translated_unknown_source_ids" in report["errors"]
    assert report["translated_extra_ids_count"] == 1
    assert report["translation_pending_count"] == 1
    assert report["translation_failed_count"] == 1
    assert report["translated_source_field_mismatch_count"] == 1
    assert report["translated_missing_meaning_count"] >= 1
    assert report["translated_missing_source_hash_count"] >= 1


def test_audit_source_identity_error_and_translation_review_semantics():
    first = source("1")
    second = source("2")
    source_payload = {"entries": [first, second, dict(first)]}
    translated_payload = {"entries": [
        translated("1", translation_reviewed=True),
        translated("2", translation_reviewed=True),
    ]}
    report = quality.audit_vocabulary(source_payload, translated_payload)
    assert "source_identity_errors" in report["errors"]
    assert not report["translation_completion"]
    assert not report["semantic_completion"]


def test_semantic_completion_requires_all_reviewed_and_no_needs_review():
    original = source()
    reviewed = translated(translation_reviewed=True)
    report = quality.audit_vocabulary(
        {"entries": [original]}, {"entries": [reviewed]}
    )
    assert report["translation_completion"]
    assert report["semantic_completion"]

    flagged = translated(translation_status="needs_review", translation_reviewed=True)
    report = quality.audit_vocabulary(
        {"entries": [original]}, {"entries": [flagged]}
    )
    assert report["translation_completion"]
    assert not report["semantic_completion"]


def test_translation_audit_detects_every_preserved_field_mismatch():
    original = source()
    for field in quality.PRESERVED_FIELDS:
        changed = translated(**{field: "different"})
        report = quality.audit_vocabulary(
            {"entries": [original]}, {"entries": [changed]}
        )
        assert report["translated_source_field_mismatch_count"] == 1



def test_audit_records_invalid_usage_for_a_matched_translation():
    issues = quality._new_translation_issues()
    original = source("usage")
    row = translated("usage", translation_usage={"prompt_tokens": -1})
    quality._record_translation_issues("usage", row, original, issues)
    assert issues["invalid_usage"] == ["usage"]



def test_internal_record_inspector_covers_invalid_failed_reviewed_and_usage_rows():
    issues = quality._new_translation_issues()
    original = source("valid")
    quality._record_translation_issues(
        "valid",
        translated("valid", translation_reviewed=True),
        original,
        issues,
    )
    quality._record_translation_issues(
        "invalid", translated("invalid", translation_status="unknown"),
        source("invalid"), issues,
    )
    quality._record_translation_issues(
        "failed", translated("failed", translation_status="translation_failed"),
        source("failed"), issues,
    )
    quality._record_translation_issues(
        "usage", translated("usage", translation_usage={"prompt_tokens": -1}),
        source("usage"), issues,
    )
    assert issues["reviewed_count"] == 1
    assert issues["invalid_status"] == ["invalid"]
    assert issues["failed_count"] == 1
    assert issues["invalid_usage"] == ["usage"]
