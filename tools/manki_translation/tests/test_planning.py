"""Tests for corpus-wide untranslated-word planning."""
from __future__ import annotations

import json

import pytest

from manki_translation.planning import build_translation_plan
from manki_translation.translator import _context_hash


def _row(index: int) -> dict:
    return {
        "source_row_id": f"row-{index}",
        "word": f"word-{index}",
        "topic": "General",
        "category": "Other",
        "part_of_speech": "noun",
        "cefr_level": "A1",
    }


def test_max_words_caps_untranslated_rows_globally_across_shards(tmp_path):
    rows = [_row(index) for index in range(7)]
    source = tmp_path / "source.json"
    resume = tmp_path / "resume"
    resume.mkdir()
    source.write_text(json.dumps({"entries": rows}), encoding="utf-8")

    completed = []
    for index in (0, 1, 4):
        row = {
            **rows[index],
            "meaning_vi": f"nghĩa {index}",
            "translation_status": "translated_unreviewed",
            "translation_source_hash": _context_hash(rows[index]),
        }
        completed.append(row)
    (resume / "shard-0.json").write_text(
        json.dumps({"entries": rows[:4]}), encoding="utf-8"
    )
    (resume / "shard-1.json").write_text(
        json.dumps({"entries": rows[4:] }), encoding="utf-8"
    )
    # Overlay translated rows onto their respective checkpoint shards.
    shard_zero = [dict(row) for row in rows[:4]]
    shard_one = [dict(row) for row in rows[4:]]
    for row in completed:
        target = shard_zero if row["source_row_id"] in {f"row-{i}" for i in range(4)} else shard_one
        position = int(row["source_row_id"].split("-")[1]) % 4
        target[position] = row
    (resume / "shard-0.json").write_text(
        json.dumps({"entries": shard_zero}), encoding="utf-8"
    )
    (resume / "shard-1.json").write_text(
        json.dumps({"entries": shard_one}), encoding="utf-8"
    )

    plan = build_translation_plan(
        source, resume, max_words=2, shard_size=4, shard_count=2
    )

    assert plan["eligible_untranslated"] == 4
    assert plan["selected_words"] == 2
    assert plan["shards"] == {
        "0": ["row-2", "row-3"],
        "1": [],
    }


def test_zero_limit_means_all_untranslated_and_stale_context_is_pending(tmp_path):
    rows = [_row(index) for index in range(3)]
    source = tmp_path / "source.json"
    resume = tmp_path / "resume"
    resume.mkdir()
    source.write_text(json.dumps({"entries": rows}), encoding="utf-8")
    stale = {
        **rows[0],
        "meaning_vi": "nghĩa cũ",
        "translation_status": "translated_unreviewed",
        "translation_source_hash": "stale-hash",
    }
    valid = {
        **rows[1],
        "meaning_vi": "nghĩa",
        "translation_status": "needs_review",
        "translation_source_hash": _context_hash(rows[1]),
    }
    (resume / "shard-0.json").write_text(
        json.dumps({"entries": [stale, valid, rows[2]]}), encoding="utf-8"
    )

    plan = build_translation_plan(
        source, resume, max_words=0, shard_size=3, shard_count=1
    )

    assert plan["eligible_untranslated"] == 2
    assert plan["selected_words"] == 2
    assert plan["shards"]["0"] == ["row-0", "row-2"]


@pytest.mark.parametrize("max_words", [-1])
def test_negative_limit_is_rejected(tmp_path, max_words):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": [_row(0)]}), encoding="utf-8")
    with pytest.raises(ValueError, match="max_words must be >= 0"):
        build_translation_plan(source, tmp_path / "resume", max_words=max_words)


def test_failed_rows_still_consume_the_untranslated_budget(tmp_path):
    rows = [_row(index) for index in range(3)]
    source = tmp_path / "source.json"
    resume = tmp_path / "resume"
    resume.mkdir()
    source.write_text(json.dumps({"entries": rows}), encoding="utf-8")
    failed = {
        **rows[0],
        "meaning_vi": None,
        "translation_status": "translation_failed",
        "translation_source_hash": _context_hash(rows[0]),
    }
    (resume / "shard-0.json").write_text(
        json.dumps({"entries": [failed, rows[1], rows[2]]}), encoding="utf-8"
    )

    plan = build_translation_plan(
        source, resume, max_words=1, shard_size=3, shard_count=1
    )

    assert plan["eligible_untranslated"] == 3
    assert plan["selected_words"] == 1
    assert plan["shards"]["0"] == ["row-0"]


def test_planning_main_writes_one_json_file_per_shard(tmp_path, monkeypatch, capsys):
    from manki_translation import planning

    source = tmp_path / "source.json"
    resume = tmp_path / "resume"
    output = tmp_path / "plan"
    resume.mkdir()
    source.write_text(json.dumps({"entries": [_row(0), _row(1)]}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", [
        "manki-translation-planning",
        "--source", str(source),
        "--resume-dir", str(resume),
        "--output-dir", str(output),
        "--max-words", "1",
    ])

    planning.main()

    assert json.loads((output / "shard-0.json").read_text(encoding="utf-8")) == ["row-0"]
    assert json.loads((output / "shard-1.json").read_text(encoding="utf-8")) == []
    summary = json.loads((output / "plan-summary.json").read_text(encoding="utf-8"))
    assert summary["selected_words"] == 1
    assert '"selected_words": 1' in capsys.readouterr().out


@pytest.mark.parametrize(
    ("payload", "options", "message"),
    [
        ("[]", {}, "Source JSON must contain"),
        (json.dumps({"entries": [None]}), {}, "Source entries must be JSON objects"),
        (json.dumps({"entries": [{"word": "missing-id"}]}), {}, "missing source_row_id"),
        (json.dumps({"entries": [_row(0), _row(0)]}), {}, "duplicate source_row_id"),
        (json.dumps({"entries": [_row(0), _row(1)]}), {"shard_size": 1, "shard_count": 1}, "exceeds configured shard capacity"),
    ],
)
def test_source_validation_rejects_invalid_corpus(tmp_path, payload, options, message):
    source = tmp_path / "source.json"
    source.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        build_translation_plan(source, tmp_path / "resume", **options)


@pytest.mark.parametrize(
    ("checkpoint_payload", "message"),
    [
        ("[]", "Invalid checkpoint artifact"),
        (json.dumps({"entries": [None]}), "Invalid row in checkpoint artifact"),
        (json.dumps({"entries": [{"source_row_id": "unknown"}]}), "Unknown or missing checkpoint"),
        (json.dumps({"entries": [_row(0), _row(0)]}), "Duplicate checkpoint source_row_id"),
    ],
)
def test_resume_checkpoint_validation_rejects_corruption(
    tmp_path, checkpoint_payload, message
):
    source = tmp_path / "source.json"
    resume = tmp_path / "resume"
    resume.mkdir()
    source.write_text(json.dumps({"entries": [_row(0)]}), encoding="utf-8")
    (resume / "shard-0.json").write_text(checkpoint_payload, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        build_translation_plan(
            source, resume, max_words=1, shard_size=1, shard_count=1
        )


@pytest.mark.parametrize(
    ("shard_size", "shard_count"),
    [(0, 1), (1, 0)],
)
def test_invalid_shard_configuration_is_rejected(tmp_path, shard_size, shard_count):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": [_row(0)]}), encoding="utf-8")
    with pytest.raises(ValueError, match="shard_size and shard_count must be >= 1"):
        build_translation_plan(
            source, tmp_path / "resume",
            shard_size=shard_size, shard_count=shard_count,
        )
