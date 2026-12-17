"""Unit coverage for translation retries, journaling, and reporting helpers."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import manki_translation.translator as module
from manki_translation.translator import (
    OpenAITranslator,
    TranslationError,
    _TranslationRun,
    _TranslationStats,
)


def row(row_id="r1", **changes):
    return {
        "source_row_id": row_id,
        "word": "bank",
        "topic": "Finance",
        "category": "Money",
        "part_of_speech": "noun",
        "cefr_level": "B1",
        **changes,
    }


def fake_client(response=None):
    completions = SimpleNamespace(create=lambda **_kwargs: response)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def test_usage_helpers_cover_absent_optional_metadata():
    assert module._usage_from_response(SimpleNamespace(usage=None)) == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cached_tokens": 0,
    }
    usage = SimpleNamespace(prompt_tokens=3, completion_tokens=4)
    assert module._usage_from_response(SimpleNamespace(usage=usage)) == {
        "prompt_tokens": 3,
        "completion_tokens": 4,
        "total_tokens": 7,
        "cached_tokens": 0,
    }
    assert module._add_usage({"prompt_tokens": 2}, {"completion_tokens": 5}) == {
        "prompt_tokens": 2,
        "completion_tokens": 5,
        "total_tokens": 0,
        "cached_tokens": 0,
    }


def test_openai_constructor_validates_configuration_and_close_is_optional(monkeypatch):
    monkeypatch.delenv("AI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="AI_MODEL must be configured"):
        OpenAITranslator(client=fake_client())
    monkeypatch.setenv("AI_MODEL", "env-model")
    with pytest.raises(ValueError, match="Set OPENAI_API_KEY"):
        OpenAITranslator()
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    translator = OpenAITranslator(client=fake_client(), model=None)
    assert translator.model == "env-model"
    translator.close()

    closed = []
    client = SimpleNamespace(close=lambda: closed.append(True))
    OpenAITranslator(model="m", client=client).close()
    assert closed == [True]


def test_openai_constructor_uses_explicit_client_and_rejects_bad_retry_count():
    with pytest.raises(ValueError, match="max_retries must be >= 1"):
        OpenAITranslator(model="m", client=fake_client(), max_retries=0)
    translator = OpenAITranslator(
        model="m", client=fake_client(), api_key=None, base_url="https://example.test"
    )
    assert translator.model == "m"


def test_openai_translator_retries_empty_content_and_accumulates_usage():
    responses = [
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=""))],
            usage=SimpleNamespace(prompt_tokens=2, completion_tokens=1, total_tokens=3),
        ),
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
                "meaning_vi": "ngân hàng",
                "needs_review": False,
                "review_reason": None,
            })))],
            usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2, total_tokens=5),
        ),
    ]
    calls = []
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: (calls.append(kwargs), responses.pop(0))[1]
    )))
    sleeps = []
    translator = OpenAITranslator(
        model="m", client=client, max_retries=2, sleep=sleeps.append
    )
    result = translator.translate_one(row())
    assert len(calls) == 2
    assert sleeps == [1]
    assert result["translation_usage"]["total_tokens"] == 8


def test_openai_translator_returns_usage_snapshot_after_all_attempts_fail():
    client = fake_client(SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="not-json"))],
        usage=SimpleNamespace(prompt_tokens=7, completion_tokens=2, total_tokens=9),
    ))
    translator = OpenAITranslator(model="m", client=client, max_retries=1)
    with pytest.raises(TranslationError) as caught:
        translator.translate_one(row())
    assert caught.value.usage_snapshot()["total_tokens"] == 9


def test_atomic_write_cleans_temporary_file_when_replace_fails(tmp_path, monkeypatch):
    target = tmp_path / "output.json"

    def fail_replace(_source, _target):
        raise OSError("replace failed")

    monkeypatch.setattr(module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        module._atomic_write(target, {"ok": True})
    assert not target.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_journal_read_handles_missing_blank_and_invalid_records(tmp_path):
    missing = tmp_path / "missing.jsonl"
    assert module._read_journal(missing) == []
    path = tmp_path / "journal.jsonl"
    path.write_text("\n" + json.dumps({"source_row_id": "1"}) + "\n", encoding="utf-8")
    assert module._read_journal(path) == [{"source_row_id": "1"}]

    path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid translation journal record"):
        module._read_journal(path)


def test_journal_rejects_corruption_before_final_line(tmp_path):
    path = tmp_path / "journal.jsonl"
    path.write_text(
        json.dumps({"source_row_id": "1"}) + "\n{broken}\n"
        + json.dumps({"source_row_id": "2"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Corrupt translation journal at line 2"):
        module._read_journal(path)


def test_journal_append_repairs_missing_trailing_newline_and_clear_is_safe(tmp_path):
    path = tmp_path / "journal.jsonl"
    path.write_text('{"source_row_id":"first"}', encoding="utf-8")
    module._append_journal(path, {"source_row_id": "second"})
    assert len(module._read_journal(path)) == 2
    module._clear_journal(path)
    assert path.read_text(encoding="utf-8") == ""
    module._clear_journal(tmp_path / "absent.jsonl")


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ([None], "must be a JSON object"),
        ([{}], "is missing source_row_id"),
        ([row(), row()], "duplicate source_row_id"),
    ],
)
def test_index_entries_rejects_invalid_ids(entries, message):
    with pytest.raises(ValueError, match=message):
        module._index_entries(entries, label="Input entries")


def test_output_helpers_include_extra_rows_usage_and_status_counts():
    translated = {
        **row(),
        "meaning_vi": "ngân hàng",
        "translation_status": "translated_unreviewed",
        "translation_usage": {"prompt_tokens": 4, "completion_tokens": 2},
    }
    extra = {
        **row("extra"),
        "meaning_vi": "bờ sông",
        "translation_status": "needs_review",
        "translation_usage": {"total_tokens": 3},
    }
    translator = SimpleNamespace(provider="local", model="test-model")
    payload = module._build_output(
        {"entries": [row()]},
        {"r1": translated, "extra": extra},
        translator,
    )
    assert [item["source_row_id"] for item in payload["entries"]] == ["r1", "extra"]
    assert payload["translation"]["needs_review_count"] == 1
    assert payload["translation"]["usage"]["prompt_tokens"] == 4
    assert module._usage_totals([translated, extra])["total_tokens"] == 3


def test_load_translation_state_validates_files_and_ignores_stale_journal(tmp_path):
    source_path = tmp_path / "source.json"
    output_path = tmp_path / "output.json"
    source_path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="Input JSON must contain"):
        module._load_translation_state(source_path, output_path)

    source_path.write_text(json.dumps({"entries": [row()]}), encoding="utf-8")
    output_path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="Output JSON must contain"):
        module._load_translation_state(source_path, output_path)

    output_path.unlink()
    journal = module._journal_path(output_path)
    journal.write_text(
        json.dumps({
            "source_row_id": "r1",
            "source_hash": "stale",
            "result": {"meaning_vi": "stale"},
        }) + "\n" + json.dumps({
            "source_row_id": "r1",
            "source_hash": module._context_hash(row()),
            "result": "not-an-object",
        }) + "\n",
        encoding="utf-8",
    )
    _source, output, _journal = module._load_translation_state(source_path, output_path)
    assert "meaning_vi" not in output["r1"]


@pytest.mark.parametrize(
    ("status", "retry", "expected"),
    [
        ("translated_unreviewed", False, True),
        ("needs_review", False, True),
        ("translation_failed", False, True),
        ("translation_failed", True, False),
        ("unknown", False, False),
    ],
)
def test_should_skip_translation_status_matrix(status, retry, expected):
    previous = {
        "translation_status": status,
        "translation_source_hash": "hash",
    }
    assert module._should_skip_translation(previous, "hash", retry) is expected


def test_failed_translation_preserves_usage_from_translation_error():
    error = TranslationError("failed", {
        "prompt_tokens": 3, "completion_tokens": 2,
        "total_tokens": 5, "cached_tokens": 1,
    })
    updated, usage, failure = module._build_failed_translation(
        row(), row(), "hash", SimpleNamespace(model="m"), error
    )
    assert updated["translation_status"] == "translation_failed"
    assert usage["total_tokens"] == 5
    assert failure["source_row_id"] == "r1"


def test_translate_one_row_skip_failure_and_success_paths():
    source = row()
    previous = {
        **source,
        "translation_status": "translated_unreviewed",
        "translation_source_hash": module._context_hash(source),
    }
    output, outcome, usage, failure = module._translate_one_row(
        source, {"r1": previous}, SimpleNamespace(translate_one=lambda _row: None), False
    )
    assert output is None and outcome == "skipped" and not usage and failure is None

    class Broken:
        model = "m"
        def translate_one(self, _record):
            raise ValueError("bad input")

    output, outcome, usage, failure = module._translate_one_row(
        source, {}, Broken(), False
    )
    assert outcome == "failed"
    assert output["translation_status"] == "translation_failed"
    assert failure["source_row_id"] == "r1"

    class Good:
        def translate_one(self, _record):
            return {"meaning_vi": "ngân hàng", "translation_usage": {"total_tokens": 2}}

    output, outcome, usage, failure = module._translate_one_row(source, {}, Good(), False)
    assert outcome == "translated"
    assert output["translation_source_hash"] == module._context_hash(source)
    assert usage["total_tokens"] == 2
    assert failure is None


def test_translation_cost_and_report_cover_pricing_branches(tmp_path):
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
        "cached_tokens": 40,
    }
    assert module._translation_cost("other-model", usage) is None
    assert module._translation_cost("gpt-6-luna", usage) is not None
    run = _TranslationRun(
        source={"entries": [row()]},
        rows=[row()],
        output_by_id={"r1": {
            **row(), "translation_status": "needs_review",
        }},
        translator=SimpleNamespace(model="unknown"),
        journal=tmp_path / "journal",
        output_path=tmp_path / "output",
        options=(10, False),
    )
    stats = _TranslationStats()
    report = module._translation_report(run, stats)
    assert report["needs_review_total"] == 1
    assert "No price estimate" in report["pricing_note"]



def test_record_translation_rejects_missing_updated_row(tmp_path, monkeypatch):
    run = _TranslationRun(
        source={"entries": [row()]},
        rows=[row()],
        output_by_id={},
        translator=SimpleNamespace(),
        journal=tmp_path / "journal.jsonl",
        output_path=tmp_path / "output.json",
        options=(1, False),
    )
    monkeypatch.setattr(
        module, "_translate_one_row",
        lambda *_args: (None, "translated", {}, None),
    )
    with pytest.raises(RuntimeError, match="did not include an updated row"):
        module._record_translation(run, _TranslationStats(), row())


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"limit": -1}, "limit must be >= 0"),
        ({"start_index": -1}, "start_index must be >= 0"),
        ({"checkpoint_interval": 0}, "checkpoint_interval must be >= 1"),
    ],
)
def test_translate_vocabulary_rejects_invalid_run_options(
    tmp_path, options, message
):
    with pytest.raises(ValueError, match=message):
        module.translate_vocabulary(
            tmp_path / "unused-input.json",
            tmp_path / "unused-output.json",
            SimpleNamespace(),
            **options,
        )
