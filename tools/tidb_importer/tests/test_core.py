from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from manki_tidb_importer.core import ImportValidationError, validate_corpus


def _source_hash(row: dict[str, object]) -> str:
    context = {
        key: (str(row.get(key)).strip() or None) if row.get(key) is not None else None
        for key in ("word", "part_of_speech", "topic", "category", "cefr_level")
    }
    encoded = json.dumps(context, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _row(source_id: str, word: str) -> dict[str, object]:
    return {
        "source_row_id": source_id,
        "word": word,
        "topic": "Animals",
        "category": "Animals",
        "part_of_speech": "noun",
        "cefr_level": "A1",
        "word_list": "Test list",
        "sublist_id": "test",
        "word_list_url": "https://example.test/list",
        "word_url": "https://example.test/word",
    }


def _write(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text(json.dumps({"entries": rows}, ensure_ascii=False), encoding="utf-8")
    return path


def _translated(source: dict[str, object], meaning: str) -> dict[str, object]:
    return {
        **source,
        "meaning_vi": meaning,
        "translation_status": "translated_unreviewed",
        "translation_model": "test-model",
        "translation_reviewed": False,
        "translation_review_reason": None,
        "translation_usage": None,
        "translation_source_hash": _source_hash(source),
    }


def test_validates_full_source_and_translation_set(tmp_path: Path) -> None:
    source = [_row("row-1", "cat"), _row("row-2", "dog")]
    translated = [_translated(row, f"dịch {row['word']}") for row in source]
    corpus = validate_corpus(
        _write(tmp_path / "source.json", source),
        [("49744958866", _write(tmp_path / "translated.json", translated))],
        expected_rows=2,
    )
    assert len(corpus.source_rows) == 2
    assert len(corpus.canonical) == 2
    assert not corpus.conflict_ids


def test_rejects_duplicate_source_ids(tmp_path: Path) -> None:
    source = [_row("row-1", "cat"), _row("row-1", "dog")]
    with pytest.raises(ImportValidationError, match="duplicate source_row_id"):
        validate_corpus(_write(tmp_path / "source.json", source), [], expected_rows=2)


def test_rejects_stale_translation_source_hash(tmp_path: Path) -> None:
    source = [_row("row-1", "cat")]
    translated = _translated(source[0], "mèo")
    translated["translation_source_hash"] = "0" * 64
    with pytest.raises(ImportValidationError, match="stale or invalid"):
        validate_corpus(
            _write(tmp_path / "source.json", source),
            [("49744958866", _write(tmp_path / "translated.json", [translated]))],
            expected_rows=1,
        )


def test_detects_conflicts_and_uses_highest_priority(tmp_path: Path) -> None:
    source = [_row("row-1", "cat"), _row("row-2", "dog")]
    first = [_translated(row, f"bản A {row['word']}") for row in source]
    second = [_translated(row, f"bản B {row['word']}") for row in source]
    corpus = validate_corpus(
        _write(tmp_path / "source.json", source),
        [
            ("49985143777", _write(tmp_path / "a.json", first)),
            ("49989699462", _write(tmp_path / "b.json", second)),
        ],
        expected_rows=2,
    )
    assert corpus.conflict_ids == {"row-1", "row-2"}
    assert corpus.canonical["row-1"] == ("49985143777", 30)


def test_rejects_source_field_drift(tmp_path: Path) -> None:
    source = [_row("row-1", "cat")]
    translated = _translated(source[0], "mèo")
    translated["word"] = "kitten"
    with pytest.raises(ImportValidationError, match="source field mismatch"):
        validate_corpus(
            _write(tmp_path / "source.json", source),
            [("49744958866", _write(tmp_path / "translated.json", [translated]))],
            expected_rows=1,
        )
