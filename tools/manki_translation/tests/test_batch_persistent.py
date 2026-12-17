"""Tests for durable M2 Batch collection."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from manki_translation.batch_persistent import (
    _append_journal,
    _read_journal,
    _select_pending,
    collect_batch,
)


def _row(row_id: str, meaning: str | None = None) -> dict:
    row = {
        "source_row_id": row_id,
        "word": f"word-{row_id}",
        "topic": "General",
        "category": "Vocabulary",
        "part_of_speech": "noun",
        "cefr_level": "B1",
    }
    if meaning is not None:
        row["meaning_vi"] = meaning
    return row


def test_select_pending_skips_existing_translations_and_selects_exact_500():
    source = [_row(str(i)) for i in range(502)]
    checkpoint = [_row(str(i), f"nghĩa {i}") for i in range(2)]
    selected = _select_pending(source, checkpoint, 500)
    assert len(selected) == 500
    assert selected[0]["source_row_id"] == "2"
    assert selected[-1]["source_row_id"] == "501"


def test_select_pending_rejects_non_500_limit():
    with pytest.raises(ValueError, match="exactly 500"):
        _select_pending([], [], 10)


def test_journal_discards_only_torn_final_line(tmp_path: Path):
    path = tmp_path / "state.jsonl"
    _append_journal(path, {"source_row_id": "one", "result": {"meaning_vi": "một"}})
    with path.open("ab") as stream:
        stream.write(b'{"broken":')
    records = _read_journal(path)
    assert len(records) == 1
    assert path.read_bytes().endswith(b"\n")


def test_collect_persists_valid_rows_one_by_one_and_reports_missing(tmp_path: Path, monkeypatch):
    source_rows = [_row(f"r{i}") for i in range(30_731)]
    selected = source_rows[:500]
    checkpoint_path = tmp_path / "checkpoint.json"
    manifest_path = tmp_path / "manifest.json"
    source_path = tmp_path / "source.json"
    journal_path = tmp_path / "journal.jsonl"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    checkpoint_path.write_text(json.dumps({
        "source_count": 30_731,
        "translated_record_count": 0,
        "entries": [],
    }), encoding="utf-8")
    from manki_translation.batch_pilot import _custom_id
    manifest_path.write_text(json.dumps({
        "milestone": "M2",
        "model": "test-model",
        "source_row_ids": [row["source_row_id"] for row in selected],
        "persisted_source_row_ids": [],
        "batch_id": "batch-test",
    }), encoding="utf-8")
    output_lines = []
    for row in selected[:2]:
        output_lines.append(json.dumps({
            "custom_id": _custom_id(row["source_row_id"]),
            "response": {
                "status_code": 200,
                "body": {
                    "choices": [{"message": {"content": json.dumps({
                        "meaning_vi": "nghĩa",
                        "needs_review": False,
                        "review_reason": None,
                    })}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                },
            },
        }))
    fake = SimpleNamespace(
        batches=SimpleNamespace(retrieve=lambda _: SimpleNamespace(
            id="batch-test", status="completed", output_file_id="file-output",
            error_file_id=None,
        )),
        files=SimpleNamespace(content=lambda _: SimpleNamespace(
            content=("\n".join(output_lines)).encode("utf-8")
        )),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    report = collect_batch(source_path, checkpoint_path, manifest_path, journal_path, client=fake)
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert report["persisted"] == 2
    assert report["missing"] == 498
    assert checkpoint["translated_record_count"] == 2
    assert len(_read_journal(journal_path)) == 2
    assert manifest["status"] == "partial"
    assert all(row["meaning_vi"] == "nghĩa" for row in checkpoint["entries"])


def test_collect_resumes_non_completed_batch_without_resubmitting(tmp_path: Path, monkeypatch):
    source_rows = [_row(f"r{i}") for i in range(30_731)]
    source_path = tmp_path / "source.json"
    checkpoint_path = tmp_path / "checkpoint.json"
    manifest_path = tmp_path / "manifest.json"
    journal_path = tmp_path / "journal.jsonl"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    checkpoint_path.write_text(
        json.dumps({"entries": [], "translated_record_count": 0}),
        encoding="utf-8",
    )
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "model": "test-model",
        "source_row_ids": [row["source_row_id"] for row in source_rows[:500]],
        "persisted_source_row_ids": [], "batch_id": "existing-batch",
    }), encoding="utf-8")
    fake = SimpleNamespace(
        batches=SimpleNamespace(retrieve=lambda batch_id: SimpleNamespace(
            id=batch_id, status="in_progress", output_file_id=None, error_file_id=None,
        )),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    result = collect_batch(source_path, checkpoint_path, manifest_path, journal_path, client=fake)
    assert result["batch_id"] == "existing-batch"
    assert result["status"] == "in_progress"
    assert result["persisted"] == 0


def test_collect_replays_journal_before_polling_existing_batch(tmp_path: Path, monkeypatch):
    source_rows = [_row(f"r{i}") for i in range(30_731)]
    source_path = tmp_path / "source.json"
    checkpoint_path = tmp_path / "checkpoint.json"
    manifest_path = tmp_path / "manifest.json"
    journal_path = tmp_path / "journal.jsonl"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    checkpoint_path.write_text(
        json.dumps({"entries": [], "translated_record_count": 0}),
        encoding="utf-8",
    )
    row = source_rows[0]
    from manki_translation.translator import _context_hash
    result = {
        **row,
        "meaning_vi": "nghĩa đã lưu",
        "translation_status": "translated_unreviewed",
        "translation_model": "test-model",
        "translation_reviewed": False,
        "translation_review_reason": None,
        "translation_usage": {
            "prompt_tokens": 1,
            "completion_tokens": 1,
            "total_tokens": 2,
            "cached_tokens": 0,
        },
        "translation_source_hash": _context_hash(row),
    }
    _append_journal(journal_path, {
        "source_row_id": row["source_row_id"],
        "source_hash": _context_hash(row),
        "result": result,
    })
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "model": "test-model",
        "source_row_ids": [item["source_row_id"] for item in source_rows[:500]],
        "persisted_source_row_ids": [], "batch_id": "existing-batch",
    }), encoding="utf-8")
    fake = SimpleNamespace(
        batches=SimpleNamespace(retrieve=lambda batch_id: SimpleNamespace(
            id=batch_id, status="in_progress", output_file_id=None, error_file_id=None,
        )),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    report = collect_batch(source_path, checkpoint_path, manifest_path, journal_path, client=fake)
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    assert report["status"] == "in_progress"
    assert report["persisted"] == 1
    assert checkpoint["translated_record_count"] == 1
    assert checkpoint["entries"][0]["meaning_vi"] == "nghĩa đã lưu"
