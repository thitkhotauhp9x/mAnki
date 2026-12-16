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
