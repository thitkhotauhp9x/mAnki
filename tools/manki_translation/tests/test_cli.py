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
    assert json.loads(output.read_text())["entries"][0]["translation_status"] == "translation_failed"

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
