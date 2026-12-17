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
            content=("\n".join(output_lines) + "\n\n").encode("utf-8")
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



def _make_batch_files(tmp_path: Path, *, checkpoint_rows: list[dict] | None = None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    source_rows = [_row(f"r{i}") for i in range(30_731)]
    source_path = tmp_path / "source.json"
    checkpoint_path = tmp_path / "checkpoint.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    rows = checkpoint_rows or []
    checkpoint_path.write_text(json.dumps({
        "source_count": 30_731,
        "translated_record_count": len(rows),
        "entries": rows,
    }), encoding="utf-8")
    return source_rows, source_path, checkpoint_path


def _fake_batch_client(
    *, status="validating", output_file_id=None, output=b"", error_file_id=None
):
    return SimpleNamespace(
        files=SimpleNamespace(
            create=lambda **_: SimpleNamespace(id="input-file"),
            content=lambda _: SimpleNamespace(content=output),
        ),
        batches=SimpleNamespace(
            create=lambda **_: SimpleNamespace(id="batch-created", status=status),
            retrieve=lambda batch_id: SimpleNamespace(
                id=batch_id, status=status, output_file_id=output_file_id,
                error_file_id=error_file_id,
            ),
        ),
    )


def test_submit_batch_builds_exact_500_and_saves_batch_manifest(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import submit_batch

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    input_path = tmp_path / "requests.jsonl"
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.delenv("AI_BASE_URL", raising=False)

    result = submit_batch(
        source_path, checkpoint_path, manifest_path, input_path,
        client=_fake_batch_client(),
    )

    assert result["batch_id"] == "batch-created"
    assert result["requested_records"] == 500
    assert len(result["source_row_ids"]) == 500
    assert len(input_path.read_text(encoding="utf-8").splitlines()) == 500
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["batch_id"] == "batch-created"


def test_submit_batch_rejects_missing_credentials(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import submit_batch

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AI_MODEL", raising=False)
    with pytest.raises(ValueError, match="AI_MODEL and OPENAI_API_KEY"):
        submit_batch(
            tmp_path / "source.json", tmp_path / "checkpoint.json",
            tmp_path / "manifest.json", tmp_path / "input.jsonl",
        )


def test_submit_batch_rejects_custom_endpoint_and_existing_manifest(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import submit_batch

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setenv("AI_BASE_URL", "https://example.invalid")
    with pytest.raises(ValueError, match="official endpoint"):
        submit_batch(
            tmp_path / "source.json", tmp_path / "checkpoint.json",
            tmp_path / "manifest.json", tmp_path / "input.jsonl",
        )
    monkeypatch.delenv("AI_BASE_URL")
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError, match="collect/resume"):
        submit_batch(
            tmp_path / "source.json", tmp_path / "checkpoint.json",
            manifest, tmp_path / "input.jsonl",
        )


def test_submit_batch_rejects_wrong_source_and_checkpoint_counts(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import submit_batch

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_MODEL", "test-model")
    source_path = tmp_path / "source.json"
    checkpoint_path = tmp_path / "checkpoint.json"
    source_path.write_text(json.dumps({"entries": [_row("one")]}), encoding="utf-8")
    checkpoint_path.write_text(
        json.dumps({"entries": [], "translated_record_count": 0}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="30,731"):
        submit_batch(
            source_path, checkpoint_path, tmp_path / "manifest.json",
            tmp_path / "input.jsonl", client=_fake_batch_client(),
        )
    rows, source_path, checkpoint_path = _make_batch_files(tmp_path / "valid")
    checkpoint_path.write_text(json.dumps({
        "entries": [], "translated_record_count": 1,
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="count metadata"):
        submit_batch(
            source_path, checkpoint_path, tmp_path / "manifest-2.json",
            tmp_path / "input-2.jsonl", client=_fake_batch_client(),
        )


def test_submit_batch_rejects_custom_id_collisions(tmp_path: Path, monkeypatch):
    import manki_translation.batch_persistent as batch_module

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setattr(batch_module, "_custom_id", lambda _: "same")
    with pytest.raises(ValueError, match="custom_id collision"):
        batch_module.submit_batch(
            source_path, checkpoint_path, tmp_path / "manifest.json",
            tmp_path / "input.jsonl", client=_fake_batch_client(),
        )


def test_persist_one_rejects_invalid_source_hash_fields_and_meaning(tmp_path: Path):
    from manki_translation.batch_persistent import _persist_one
    from manki_translation.translator import _context_hash

    source = _row("source")
    base = {
        **source,
        "meaning_vi": "nghĩa",
        "translation_source_hash": _context_hash(source),
    }
    checkpoint = {"entries": [], "translated_record_count": 0}
    with pytest.raises(ValueError, match="Unknown source_row_id"):
        _persist_one(tmp_path / "cp.json", tmp_path / "j.jsonl", checkpoint, {}, base)
    wrong_hash = {**base, "translation_source_hash": "wrong"}
    with pytest.raises(ValueError, match="context hash"):
        _persist_one(
            tmp_path / "cp.json", tmp_path / "j.jsonl", checkpoint,
            {"source": source}, wrong_hash,
        )
    changed = {**base, "word": "changed"}
    with pytest.raises(ValueError, match="Preserved source field"):
        _persist_one(
            tmp_path / "cp.json", tmp_path / "j.jsonl", checkpoint,
            {"source": source}, changed,
        )
    empty = {**base, "meaning_vi": "  "}
    with pytest.raises(ValueError, match="Empty meaning_vi"):
        _persist_one(
            tmp_path / "cp.json", tmp_path / "j.jsonl", checkpoint,
            {"source": source}, empty,
        )


def test_persist_one_does_not_replace_existing_meaning_and_replaces_blank(tmp_path: Path):
    from manki_translation.batch_persistent import _persist_one
    from manki_translation.translator import _context_hash

    source = _row("source")
    result = {
        **source, "meaning_vi": "mới",
        "translation_source_hash": _context_hash(source),
    }
    checkpoint = {
        "entries": [{**source, "meaning_vi": "cũ"}],
        "translated_record_count": 1,
    }
    _persist_one(
        tmp_path / "cp.json", tmp_path / "j.jsonl", checkpoint,
        {"source": source}, result,
    )
    assert checkpoint["entries"][0]["meaning_vi"] == "cũ"
    checkpoint["entries"][0]["meaning_vi"] = " "
    _persist_one(
        tmp_path / "cp.json", tmp_path / "j.jsonl", checkpoint,
        {"source": source}, result,
    )
    assert checkpoint["entries"][0]["meaning_vi"] == "mới"


def test_replay_journal_skips_stale_and_already_translated_rows(tmp_path: Path):
    from manki_translation.batch_persistent import _replay_journal
    from manki_translation.translator import _context_hash

    source = _row("source")
    valid = {
        **source, "meaning_vi": "nghĩa",
        "translation_source_hash": _context_hash(source),
    }
    journal = tmp_path / "journal.jsonl"
    _append_journal(journal, {
        "source_row_id": "source", "source_hash": "stale", "result": valid,
    })
    checkpoint_path = tmp_path / "checkpoint.json"
    checkpoint = {"entries": [], "translated_record_count": 0}
    assert _replay_journal(checkpoint_path, journal, checkpoint, {"source": source}) == 0
    _append_journal(journal, {
        "source_row_id": "source", "source_hash": _context_hash(source), "result": valid,
    })
    checkpoint = {
        "entries": [{**source, "meaning_vi": "đã có"}],
        "translated_record_count": 1,
    }
    assert _replay_journal(checkpoint_path, journal, checkpoint, {"source": source}) == 0


def test_replay_journal_rejects_corrupted_result(tmp_path: Path):
    from manki_translation.batch_persistent import _replay_journal
    from manki_translation.translator import _context_hash

    source = _row("source")
    result = {
        **source, "word": "changed", "meaning_vi": "nghĩa",
        "translation_source_hash": _context_hash(source),
    }
    journal = tmp_path / "journal.jsonl"
    _append_journal(journal, {
        "source_row_id": "source", "source_hash": _context_hash(source), "result": result,
    })
    with pytest.raises(ValueError, match="preserved field"):
        _replay_journal(
            tmp_path / "checkpoint.json", journal,
            {"entries": [], "translated_record_count": 0}, {"source": source},
        )


def test_collect_rejects_missing_key_invalid_manifest_and_terminal_batch(
    tmp_path: Path, monkeypatch
):
    from manki_translation.batch_persistent import collect_batch

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    journal_path = tmp_path / "journal.jsonl"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        collect_batch(source_path, checkpoint_path, manifest_path, journal_path)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    manifest_path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="valid M2"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, journal_path,
            client=_fake_batch_client(),
        )
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "source_row_ids": [f"r{i}" for i in range(500)],
        "persisted_source_row_ids": [], "batch_id": "batch",
    }), encoding="utf-8")
    with pytest.raises(RuntimeError, match="failed"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, journal_path,
            client=_fake_batch_client(status="failed"),
        )


def test_collect_rejects_completed_batch_without_output_file(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import collect_batch

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "model": "test-model",
        "source_row_ids": [f"r{i}" for i in range(500)],
        "persisted_source_row_ids": [], "batch_id": "batch",
    }), encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    with pytest.raises(RuntimeError, match="no output_file_id"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, tmp_path / "journal.jsonl",
            client=_fake_batch_client(status="completed"),
        )


def test_collect_rejects_unknown_and_duplicate_custom_ids(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import collect_batch
    from manki_translation.batch_pilot import _custom_id

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    selected_ids = [f"r{i}" for i in range(500)]
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "model": "test-model",
        "source_row_ids": selected_ids, "persisted_source_row_ids": [],
        "batch_id": "batch",
    }), encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    unknown = json.dumps({"custom_id": "unknown"})
    with pytest.raises(ValueError, match="Unknown Batch custom_id"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, tmp_path / "journal.jsonl",
            client=_fake_batch_client(
                status="completed", output_file_id="out", output=unknown.encode()
            ),
        )
    valid_id = _custom_id("r0")
    duplicate = (
        json.dumps({"custom_id": valid_id})
        + "\n"
        + json.dumps({"custom_id": valid_id})
    ).encode()
    with pytest.raises(ValueError, match="Duplicate Batch custom_id"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, tmp_path / "journal-2.jsonl",
            client=_fake_batch_client(status="completed", output_file_id="out", output=duplicate),
        )


def test_collect_reports_row_level_request_errors(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import collect_batch
    from manki_translation.batch_pilot import _custom_id

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "model": "test-model",
        "source_row_ids": [f"r{i}" for i in range(500)],
        "persisted_source_row_ids": [], "batch_id": "batch",
    }), encoding="utf-8")
    output = json.dumps({
        "custom_id": _custom_id("r0"),
        "response": {"status_code": 429},
    }).encode()
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    report = collect_batch(
        source_path, checkpoint_path, manifest_path, tmp_path / "journal.jsonl",
        client=_fake_batch_client(
            status="completed", output_file_id="out", output=output,
            error_file_id="errors",
        ),
    )
    assert report["status"] == "partial"
    assert report["row_errors"] == 1
    assert report["missing"] == 499
    assert (manifest_path.with_name("m2-errors.jsonl")).read_bytes() == output


def test_batch_persistent_cli_dispatches_submit_and_collect(monkeypatch, capsys, tmp_path: Path):
    import sys
    import manki_translation.batch_persistent as batch_module

    monkeypatch.setattr(batch_module, "submit_batch", lambda *args: {"action": "submit"})
    monkeypatch.setattr(batch_module, "collect_batch", lambda *args: {"action": "collect"})
    monkeypatch.setattr(sys, "argv", [
        "batch-persistent", "submit", "--source", "s.json",
        "--checkpoint", "c.json", "--manifest", "m.json", "--input-jsonl", "i.jsonl",
    ])
    batch_module.main()
    assert json.loads(capsys.readouterr().out)["action"] == "submit"
    monkeypatch.setattr(sys, "argv", [
        "batch-persistent", "collect", "--source", "s.json",
        "--checkpoint", "c.json", "--manifest", "m.json", "--journal", "j.jsonl",
    ])
    batch_module.main()
    assert json.loads(capsys.readouterr().out)["action"] == "collect"



def test_replay_journal_rejects_result_context_hash_mismatch(tmp_path: Path):
    from manki_translation.batch_persistent import _replay_journal
    from manki_translation.translator import _context_hash

    source = _row("source")
    result = {
        **source, "meaning_vi": "nghĩa",
        "translation_source_hash": "incorrect-result-hash",
    }
    journal = tmp_path / "journal.jsonl"
    _append_journal(journal, {
        "source_row_id": "source", "source_hash": _context_hash(source), "result": result,
    })
    with pytest.raises(ValueError, match="context hash"):
        _replay_journal(
            tmp_path / "checkpoint.json", journal,
            {"entries": [], "translated_record_count": 0}, {"source": source},
        )


def test_replay_journal_replaces_existing_blank_meaning(tmp_path: Path):
    from manki_translation.batch_persistent import _replay_journal
    from manki_translation.translator import _context_hash

    source = _row("source")
    result = {
        **source, "meaning_vi": "đã khôi phục",
        "translation_source_hash": _context_hash(source),
    }
    journal = tmp_path / "journal.jsonl"
    _append_journal(journal, {
        "source_row_id": "source", "source_hash": _context_hash(source), "result": result,
    })
    checkpoint = {
        "entries": [{**source, "meaning_vi": " "}],
        "translated_record_count": 1,
    }
    assert _replay_journal(
        tmp_path / "checkpoint.json", journal, checkpoint, {"source": source}
    ) == 1
    assert checkpoint["entries"][0]["meaning_vi"] == "đã khôi phục"


def test_collect_rejects_source_corpus_with_wrong_count(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import collect_batch

    source_path = tmp_path / "source.json"
    checkpoint_path = tmp_path / "checkpoint.json"
    manifest_path = tmp_path / "manifest.json"
    source_path.write_text(json.dumps({"entries": [_row("one")]}), encoding="utf-8")
    checkpoint_path.write_text(
        json.dumps({"entries": [], "translated_record_count": 0}),
        encoding="utf-8",
    )
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "source_row_ids": [f"r{i}" for i in range(500)],
        "persisted_source_row_ids": [], "batch_id": "batch",
    }), encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    with pytest.raises(ValueError, match="30,731 unique"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, tmp_path / "journal.jsonl",
            client=_fake_batch_client(),
        )



def test_submit_batch_persists_manifest_before_batch_create_failure(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import submit_batch

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    input_path = tmp_path / "input.jsonl"
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.delenv("AI_BASE_URL", raising=False)
    fake = _fake_batch_client()
    fake.batches.create = lambda **_: (_ for _ in ()).throw(RuntimeError("batch create failed"))
    with pytest.raises(RuntimeError, match="batch create failed"):
        submit_batch(
            source_path, checkpoint_path, manifest_path, input_path, client=fake,
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["input_file_id"] == "input-file"
    assert manifest["batch_id"] is None
    assert manifest["status"] == "uploaded"
    with pytest.raises(FileExistsError, match="collect/resume"):
        submit_batch(
            source_path, checkpoint_path, manifest_path, input_path, client=fake,
        )



def test_collect_saves_error_file_even_without_output_file(tmp_path: Path, monkeypatch):
    from manki_translation.batch_persistent import collect_batch

    _, source_path, checkpoint_path = _make_batch_files(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({
        "milestone": "M2", "model": "test-model",
        "source_row_ids": [f"r{i}" for i in range(500)],
        "persisted_source_row_ids": [], "batch_id": "batch",
    }), encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    with pytest.raises(RuntimeError, match="no output_file_id"):
        collect_batch(
            source_path, checkpoint_path, manifest_path, tmp_path / "journal.jsonl",
            client=_fake_batch_client(
                status="completed", error_file_id="errors", output=b"request failed",
            ),
        )
    assert (manifest_path.with_name("m2-errors.jsonl")).read_bytes() == b"request failed"
