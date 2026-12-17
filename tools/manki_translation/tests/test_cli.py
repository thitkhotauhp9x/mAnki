import json

from manki_translation.translator import translate_vocabulary


class FakeTranslator:
    model = "test-model"

    def translate_one(self, row):
        assert row["topic"] == "Money"
        assert row["category"] == "Finance"
        return {
            "meaning_vi": "ngân hàng",
            "translation_status": "translated_unreviewed",
            "translation_model": self.model,
            "translation_reviewed": False,
            "translation_review_reason": None,
        }


def test_reads_existing_json_and_preserves_source(tmp_path):
    source = tmp_path / "vocabulary.json"
    output = tmp_path / "vocabulary_translated.json"
    payload = {"entries": [{
        "source_row_id": "finance:1", "word": "bank", "part_of_speech": "noun",
        "topic": "Money", "category": "Finance", "cefr_level": "B1",
        "word_url": "https://example.invalid/dictionary-link",
    }]}
    original = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    source.write_text(original, encoding="utf-8")

    report = translate_vocabulary(source, output, FakeTranslator())
    result = json.loads(output.read_text(encoding="utf-8"))

    assert report["translated_this_run"] == 1
    assert result["entries"][0]["meaning_vi"] == "ngân hàng"
    assert result["entries"][0]["word_url"] == payload["entries"][0]["word_url"]
    assert source.read_text(encoding="utf-8") == original


def test_resume_skips_already_translated_rows(tmp_path):
    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    source.write_text(json.dumps({"entries": [{
        "source_row_id": "finance:1", "word": "bank", "topic": "Money", "category": "Finance"
    }]}), encoding="utf-8")

    translate_vocabulary(source, output, FakeTranslator())
    report = translate_vocabulary(source, output, FakeTranslator())

    assert report["translated_this_run"] == 0
    assert report["skipped_existing"] == 1


def test_api_failure_is_recorded_and_retry_is_explicit(tmp_path):
    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    source.write_text(json.dumps({"entries": [{
        "source_row_id": "finance:1", "word": "bank", "topic": "Money", "category": "Finance"
    }]}), encoding="utf-8")

    class FailingTranslator:
        model = "test-model"

        def translate_one(self, row):
            raise RuntimeError("temporary API failure")

    report = translate_vocabulary(source, output, FailingTranslator())
    assert report["failed_this_run"] == 1
    result = json.loads(output.read_text())
    assert result["entries"][0]["translation_status"] == "translation_failed"

    retry = translate_vocabulary(source, output, FakeTranslator(), retry_failed=True)
    assert retry["translated_this_run"] == 1



def test_missing_or_duplicate_source_row_ids_are_rejected(tmp_path):
    import pytest

    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    source.write_text(json.dumps({"entries": [
        {"word": "bank", "topic": "Money", "category": "Finance"}
    ]}), encoding="utf-8")
    with pytest.raises(ValueError, match="missing source_row_id"):
        translate_vocabulary(source, output, FakeTranslator())

    source.write_text(json.dumps({"entries": [
        {"source_row_id": "same", "word": "bank"},
        {"source_row_id": "same", "word": "bank"},
    ]}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate source_row_id"):
        translate_vocabulary(source, output, FakeTranslator())


def test_changed_semantic_context_invalidates_previous_translation(tmp_path):
    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    payload = {"entries": [{
        "source_row_id": "row-1", "word": "bank", "part_of_speech": "noun",
        "topic": "Money", "category": "Finance", "cefr_level": "B1"
    }]}
    source.write_text(json.dumps(payload), encoding="utf-8")
    first = translate_vocabulary(source, output, FakeTranslator())
    assert first["translated_this_run"] == 1

    payload["entries"][0]["topic"] = "Geography"
    payload["entries"][0]["category"] = "Rivers"
    source.write_text(json.dumps(payload), encoding="utf-8")

    class ContextAwareFake:
        model = "test-model"
        def translate_one(self, row):
            assert row["topic"] == "Geography"
            assert row["category"] == "Rivers"
            return {
                "meaning_vi": "bờ sông",
                "translation_status": "translated_unreviewed",
                "translation_model": self.model,
                "translation_reviewed": False,
                "translation_review_reason": None,
            }

    second = translate_vocabulary(source, output, ContextAwareFake())
    saved = json.loads(output.read_text(encoding="utf-8"))["entries"][0]
    assert second["translated_this_run"] == 1
    assert saved["meaning_vi"] == "bờ sông"
    assert saved["topic"] == "Geography"


def test_jsonl_journal_recovers_uncheckpointed_translation(tmp_path):
    from manki_translation.translator import _append_journal, _journal_path
    import hashlib
    from manki_translation.models import translation_context

    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    row = {
        "source_row_id": "finance:1", "word": "bank", "topic": "Money",
        "category": "Finance", "part_of_speech": "noun", "cefr_level": "B1",
    }
    source.write_text(json.dumps({"entries": [row]}), encoding="utf-8")
    context_hash = hashlib.sha256(json.dumps(
        translation_context(row), ensure_ascii=False, sort_keys=True
    ).encode("utf-8")).hexdigest()
    journal = _journal_path(output)
    _append_journal(journal, {
        "source_row_id": "finance:1",
        "source_hash": context_hash,
        "result": {
            **row,
            "meaning_vi": "ngân hàng",
            "translation_status": "translated_unreviewed",
            "translation_source_hash": context_hash,
        },
    })

    class MustNotTranslate(FakeTranslator):
        def translate_one(self, row):
            raise AssertionError("Recovered row should not call the API")

    report = translate_vocabulary(source, output, MustNotTranslate())
    saved = json.loads(output.read_text(encoding="utf-8"))

    assert report["translated_this_run"] == 0
    assert report["skipped_existing"] == 1
    assert saved["entries"][0]["meaning_vi"] == "ngân hàng"
    assert journal.read_text(encoding="utf-8") == ""


def test_checkpoint_interval_batches_output_writes(tmp_path, monkeypatch):
    import manki_translation.translator as module

    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    rows = [{
        "source_row_id": f"row-{index}", "word": f"word-{index}",
        "topic": "General", "category": "Other",
    } for index in range(5)]
    source.write_text(json.dumps({"entries": rows}), encoding="utf-8")

    writes = []
    real_atomic_write = module._atomic_write

    def counted_write(path, payload):
        writes.append(path)
        real_atomic_write(path, payload)

    monkeypatch.setattr(module, "_atomic_write", counted_write)
    class BatchTranslator:
        model = "test-model"
        def translate_one(self, row):
            return {
                "meaning_vi": "nghĩa",
                "translation_status": "translated_unreviewed",
                "translation_model": self.model,
                "translation_reviewed": False,
                "translation_review_reason": None,
                "translation_usage": {
                    "prompt_tokens": 10, "completion_tokens": 2,
                    "total_tokens": 12, "cached_tokens": 0,
                },
            }

    report = translate_vocabulary(
        source, output, BatchTranslator(), checkpoint_interval=2
    )

    assert report["translated_this_run"] == 5
    assert report["checkpoints_written"] == 3
    assert len(writes) == 3
    assert report["token_usage_this_run"]["total_tokens"] == 60
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["translation"]["usage"]["total_tokens"] == 60


def test_journal_ignores_truncated_last_line(tmp_path):
    from manki_translation.translator import _read_journal

    journal = tmp_path / "translation.journal.jsonl"
    journal.write_text(
        json.dumps({"source_row_id": "row-1", "result": {}}) + "\n" + '{"source_row_id":',
        encoding="utf-8",
    )

    assert len(_read_journal(journal)) == 1
    assert journal.read_text(encoding="utf-8") == (
        json.dumps({"source_row_id": "row-1", "result": {}}) + "\n"
    )



def test_checkpoint_failure_preserves_journal_for_resume(tmp_path, monkeypatch):
    import hashlib

    import pytest

    import manki_translation.translator as module
    from manki_translation.models import translation_context
    from manki_translation.translator import _append_journal, _journal_path

    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    row = {
        "source_row_id": "row-1",
        "word": "bank",
        "part_of_speech": "noun",
        "topic": "Money",
        "category": "Finance",
        "cefr_level": "B1",
    }
    source.write_text(json.dumps({"entries": [row]}), encoding="utf-8")
    source_hash = hashlib.sha256(
        json.dumps(
            translation_context(row),
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    journal = _journal_path(output)
    _append_journal(journal, {
        "source_row_id": "row-1",
        "source_hash": source_hash,
        "result": {
            **row,
            "meaning_vi": "ngân hàng",
            "translation_status": "translated_unreviewed",
            "translation_reviewed": False,
            "translation_source_hash": source_hash,
            "translation_usage": {},
        },
    })
    original_journal = journal.read_bytes()

    def fail_checkpoint(_path, _payload):
        raise OSError("simulated checkpoint storage failure")

    monkeypatch.setattr(module, "_atomic_write", fail_checkpoint)

    class MustNotTranslate(FakeTranslator):
        def translate_one(self, record):
            raise AssertionError("Recovered translation must not be repeated")

    with pytest.raises(OSError, match="simulated checkpoint storage failure"):
        module.translate_vocabulary(source, output, MustNotTranslate())

    assert journal.read_bytes() == original_journal
    assert not output.exists()


def test_translate_vocabulary_uses_exact_planned_source_ids(tmp_path):
    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    rows = [{
        "source_row_id": f"row-{index}",
        "word": f"word-{index}",
        "topic": "Money",
        "category": "Finance",
    } for index in range(5)]
    source.write_text(json.dumps({"entries": rows}), encoding="utf-8")

    class RecordingTranslator(FakeTranslator):
        def __init__(self):
            self.translated_ids = []

        def translate_one(self, row):
            self.translated_ids.append(row["source_row_id"])
            return super().translate_one(row)

    translator = RecordingTranslator()
    report = translate_vocabulary(
        source,
        output,
        translator,
        selected_source_row_ids={"row-1", "row-4"},
    )

    assert report["selected_entries"] == 2
    assert report["translated_this_run"] == 2
    assert translator.translated_ids == ["row-1", "row-4"]


def test_translate_vocabulary_rejects_unknown_planned_source_ids(tmp_path):
    import pytest

    source, output = tmp_path / "vocabulary.json", tmp_path / "translated.json"
    source.write_text(json.dumps({"entries": [{
        "source_row_id": "row-1", "word": "bank", "topic": "Money", "category": "Finance"
    }]}), encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown selected source_row_ids"):
        translate_vocabulary(
            source, output, FakeTranslator(), selected_source_row_ids={"not-in-source"}
        )
