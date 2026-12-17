"""Coverage tests for the isolated Batch API pilot orchestration."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import manki_translation.batch_pilot as pilot


def row(row_id: str = "r1", **extra):
    return {
        "source_row_id": row_id,
        "word": "bank",
        "topic": "Finance",
        "category": "Money",
        "part_of_speech": "noun",
        "cefr_level": "B1",
        "word_list": "Core",
        "sublist_id": "core-1",
        "word_list_url": "https://example.test/list",
        "word_url": "https://example.test/bank",
        **extra,
    }


def output_line(source, *, content=None, status=200, usage=None):
    return {
        "custom_id": pilot._custom_id(source["source_row_id"]),
        "response": {
            "status_code": status,
            "body": {
                "choices": [{"message": {"content": content or json.dumps({
                    "meaning_vi": "ngân hàng",
                    "needs_review": False,
                    "review_reason": None,
                })}}],
                "usage": usage or {},
            },
        },
    }


def test_read_payload_validates_shape(tmp_path):
    path = tmp_path / "payload.json"
    path.write_text(json.dumps({"entries": []}), encoding="utf-8")
    assert pilot._read_payload(path, "source") == {"entries": []}
    path.write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValueError, match="entries array"):
        pilot._read_payload(path, "source")


def test_index_rows_rejects_non_object_missing_and_duplicate_ids():
    with pytest.raises(ValueError, match=r"source\[0\] must be an object"):
        pilot._index_rows([None], "source")
    with pytest.raises(ValueError, match="missing source_row_id"):
        pilot._index_rows([{"source_row_id": "  "}], "source")
    with pytest.raises(ValueError, match="duplicate source_row_id"):
        pilot._index_rows([row(), row()], "source")


def test_select_pending_validates_limit_and_checkpoint_identity():
    with pytest.raises(ValueError, match="limit must be >= 1"):
        pilot.select_pending([row()], [], 0)
    with pytest.raises(ValueError, match="duplicate source_row_id"):
        pilot.select_pending([row()], [row(), row()], 1)


def test_request_line_rejects_missing_word():
    with pytest.raises(ValueError, match="Missing word"):
        pilot._request_line(row(word=" "), "model")


def test_write_json_creates_parent_and_replaces_atomically(tmp_path):
    target = tmp_path / "nested" / "manifest.json"
    pilot._write_json(target, {"ok": True})
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert not target.with_name(target.name + ".tmp").exists()


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ({"custom_id": "unknown"}, "Unknown custom_id"),
        ({"custom_id": pilot._custom_id("r1"), "response": {"status_code": 500}},
         "returned HTTP 500"),
        ({"custom_id": pilot._custom_id("r1"), "response": {
            "status_code": 200, "body": {"choices": []}}},
         "no choices"),
        ({"custom_id": pilot._custom_id("r1"), "response": {
            "status_code": 200, "body": {"choices": [{"message": {"content": " "}}]}}},
         "empty content"),
    ],
)
def test_parse_output_line_rejects_invalid_batch_responses(line, message):
    with pytest.raises(ValueError, match=message):
        pilot._parse_output_line(line, {pilot._custom_id("r1"): row()}, "model")


def test_parse_output_line_normalizes_usage_and_review_fields():
    source = row()
    result = pilot._parse_output_line(
        output_line(source, content=json.dumps({
            "meaning_vi": "  bờ sông  ",
            "needs_review": True,
            "review_reason": "ambiguous",
        }), usage={
            "prompt_tokens": 11,
            "completion_tokens": 4,
            "prompt_tokens_details": {"cached_tokens": 3},
        }),
        {pilot._custom_id("r1"): source},
        "test-model",
    )
    assert result["meaning_vi"] == "bờ sông"
    assert result["translation_status"] == "needs_review"
    assert result["translation_usage"] == {
        "prompt_tokens": 11,
        "completion_tokens": 4,
        "total_tokens": 15,
        "cached_tokens": 3,
    }


def _pilot_inputs(tmp_path: Path):
    source = tmp_path / "source.json"
    checkpoint = tmp_path / "checkpoint.json"
    output = tmp_path / "out" / "pilot.json"
    manifest = tmp_path / "out" / "manifest.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    source_rows = [row(str(index)) for index in range(30_731)]
    source.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    checkpoint.write_text(json.dumps({
        "translated_record_count": 0,
        "entries": [],
    }), encoding="utf-8")
    return source, checkpoint, output, manifest, source_rows[0]


def _fake_openai(monkeypatch, source, *, status="completed", output_lines=None,
                 error_file_id=None, request_counts=None):
    class Files:
        def create(self, **kwargs):
            return SimpleNamespace(id="input-file")

        def content(self, file_id):
            if file_id == "output-file":
                data = "\n".join(json.dumps(item) for item in (output_lines or []))
                return SimpleNamespace(content=data.encode("utf-8"))
            return SimpleNamespace(content=b"error details")

    class Batches:
        def create(self, **kwargs):
            return SimpleNamespace(id="batch-1", status="in_progress")

        def retrieve(self, batch_id):
            return batch

    batch = SimpleNamespace(
        id="batch-1",
        status=status,
        request_counts=request_counts,
        output_file_id="output-file" if output_lines is not None else None,
        error_file_id=error_file_id,
    )
    client = SimpleNamespace(files=Files(), batches=Batches())
    monkeypatch.setattr(pilot, "OpenAI", lambda **kwargs: client)
    return client


def _run_args(paths):
    source, checkpoint, output, manifest, _ = paths
    return (source, checkpoint, output, manifest)


def test_run_pilot_completes_and_writes_isolated_outputs(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    line = output_line(source_row, usage={
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
        "prompt_tokens_details": {"cached_tokens": 2},
    })
    _fake_openai(monkeypatch, source_row, output_lines=[line])
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("AI_BASE_URL", raising=False)
    monkeypatch.setattr(pilot.time, "sleep", lambda _: None)

    report = pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)

    saved = json.loads(paths[2].read_text(encoding="utf-8"))
    manifest = json.loads(paths[3].read_text(encoding="utf-8"))
    assert report["returned"] == 1
    assert report["idempotency_passed"] is True
    assert report["checkpoint_modified"] is False
    assert saved["entries"][0]["meaning_vi"] == "ngân hàng"
    assert manifest["batch_id"] == "batch-1"
    assert (paths[3].with_name("m1-report.json")).is_file()


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"AI_MODEL": "", "OPENAI_API_KEY": "key"}, "AI_MODEL secret"),
        ({"AI_MODEL": "model", "OPENAI_API_KEY": ""}, "OPENAI_API_KEY secret"),
        ({"AI_MODEL": "model", "OPENAI_API_KEY": "key", "AI_BASE_URL": "https://proxy"},
         "AI_BASE_URL must be unset"),
    ],
)
def test_run_pilot_rejects_invalid_environment(tmp_path, monkeypatch, env, message):
    paths = _pilot_inputs(tmp_path)
    for key in ("AI_MODEL", "OPENAI_API_KEY", "AI_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match=message):
        pilot.run_pilot(*_run_args(paths), limit=1)


def test_run_pilot_rejects_wrong_source_count_and_checkpoint_count(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    paths[0].write_text(json.dumps({"entries": [row()]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Expected 30731"):
        pilot.run_pilot(*_run_args(paths), limit=1)

    paths = _pilot_inputs(tmp_path)
    paths[1].write_text(json.dumps({
        "translated_record_count": 2, "entries": [],
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match entries"):
        pilot.run_pilot(*_run_args(paths), limit=1)


def test_run_pilot_times_out_and_preserves_batch_id(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    _fake_openai(monkeypatch, paths[-1])
    monkeypatch.setattr(pilot.time, "monotonic", lambda: 10.0)
    with pytest.raises(TimeoutError, match="preserve batch_id"):
        pilot.run_pilot(*_run_args(paths), limit=1, timeout_seconds=0)
    manifest = json.loads(paths[3].read_text(encoding="utf-8"))
    assert manifest["status"] == "poll_timeout"


def test_run_pilot_persists_error_file_and_rejects_failed_batch(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    _fake_openai(monkeypatch, paths[-1], status="failed", error_file_id="error-file")
    monkeypatch.setattr(pilot.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="status failed"):
        pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)
    assert paths[2].with_name("m1-errors.jsonl").read_bytes() == b"error details"


def test_run_pilot_rejects_identity_mismatch_and_source_mutation(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    _fake_openai(monkeypatch, source_row, output_lines=[])
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    monkeypatch.setattr(pilot.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="identity mismatch"):
        pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)

    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    changed = output_line(source_row)
    changed["response"]["body"]["choices"][0]["message"]["content"] = json.dumps({
        "meaning_vi": "ngân hàng", "needs_review": False,
    })
    # A source field mutation is detected after the returned row is assembled.
    original_parse = pilot._parse_output_line
    def tampered(*args, **kwargs):
        result = original_parse(*args, **kwargs)
        result["topic"] = "tampered"
        return result
    monkeypatch.setattr(pilot, "_parse_output_line", tampered)
    _fake_openai(monkeypatch, source_row, output_lines=[changed])
    with pytest.raises(ValueError, match="Source field topic changed"):
        pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)



def test_run_pilot_rejects_custom_id_collisions(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    monkeypatch.setattr(pilot, "_custom_id", lambda _row_id: "same-id")
    with pytest.raises(ValueError, match="custom_id values are not unique"):
        pilot.run_pilot(*_run_args(paths), limit=2)


def test_run_pilot_rejects_whitespace_translation_and_bad_source_hash(
    tmp_path, monkeypatch
):
    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    _fake_openai(
        monkeypatch, source_row,
        output_lines=[output_line(source_row, content=json.dumps({
            "meaning_vi": " ", "needs_review": False,
        }))],
    )
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    monkeypatch.setattr(pilot.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="Empty Vietnamese translation"):
        pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)

    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    _fake_openai(monkeypatch, source_row, output_lines=[output_line(source_row)])
    real_parse = pilot._parse_output_line

    def wrong_hash(*args, **kwargs):
        result = real_parse(*args, **kwargs)
        result["translation_source_hash"] = "wrong"
        return result

    monkeypatch.setattr(pilot, "_parse_output_line", wrong_hash)
    with pytest.raises(ValueError, match="Source hash mismatch"):
        pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)


def test_run_pilot_rejects_failed_idempotency_proof(tmp_path, monkeypatch):
    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    _fake_openai(monkeypatch, source_row, output_lines=[output_line(source_row)])
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    monkeypatch.setattr(pilot.time, "sleep", lambda _: None)
    original_index = pilot._index_rows

    def hide_pilot_rows(rows, label):
        if label == "pilot output":
            return {}
        return original_index(rows, label)

    monkeypatch.setattr(pilot, "_index_rows", hide_pilot_rows)
    with pytest.raises(AssertionError, match="Idempotency check skipped"):
        pilot.run_pilot(*_run_args(paths), limit=1, poll_seconds=0)


def test_batch_pilot_main_runs_as_module(tmp_path, monkeypatch, capsys):
    import runpy
    import sys
    import openai

    paths = _pilot_inputs(tmp_path)
    source_row = paths[-1]
    client = _fake_openai(
        monkeypatch,
        source_row,
        output_lines=[output_line(source_row)],
        request_counts=SimpleNamespace(model_dump=lambda: {"completed": 1}),
    )
    monkeypatch.setattr(openai, "OpenAI", lambda **_kwargs: client)
    monkeypatch.setenv("AI_MODEL", "model")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    monkeypatch.setattr(pilot.time, "sleep", lambda _: None)
    monkeypatch.setattr(sys, "argv", [
        "manki-batch-pilot",
        "--source", str(paths[0]),
        "--checkpoint", str(paths[1]),
        "--output", str(paths[2]),
        "--manifest", str(paths[3]),
        "--limit", "1",
        "--poll-seconds", "0",
    ])

    runpy.run_module("manki_translation.batch_pilot", run_name="__main__")

    printed = json.loads(capsys.readouterr().out)
    assert printed["returned"] == 1
    assert printed["idempotency_passed"] is True
