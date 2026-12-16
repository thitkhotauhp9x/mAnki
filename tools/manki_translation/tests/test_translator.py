import json
from types import SimpleNamespace

import pytest

from manki_translation.translator import OpenAITranslator


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=response))]
        )


def fake_client(completions):
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def test_translation_prompt_includes_topic_category_pos_and_cefr():
    completions = FakeCompletions([json.dumps({
        "meaning_vi": "ngân hàng", "needs_review": False, "review_reason": None
    })])
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions), sleep=lambda _: None
    )

    result = translator.translate_one({
        "word": "bank", "part_of_speech": "noun", "topic": "Money",
        "category": "Finance", "cefr_level": "B1",
    })

    prompt = completions.calls[0]["messages"][1]["content"]
    assert '"topic": "Money"' in prompt
    assert '"category": "Finance"' in prompt
    assert '"part_of_speech": "noun"' in prompt
    assert '"cefr_level": "B1"' in prompt
    assert result["meaning_vi"] == "ngân hàng"
    assert result["translation_status"] == "translated_unreviewed"


def test_ambiguous_translation_is_flagged_for_human_review():
    completions = FakeCompletions([json.dumps({
        "meaning_vi": "bờ sông / ngân hàng", "needs_review": True,
        "review_reason": "Ngữ cảnh vẫn chưa đủ để chọn một nghĩa.",
    })])
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions), sleep=lambda _: None
    )

    result = translator.translate_one({
        "word": "bank", "topic": "General", "category": "Other"
    })

    assert result["translation_status"] == "needs_review"
    assert result["translation_reviewed"] is False
    assert result["translation_review_reason"]


def test_missing_word_fails_before_api_request():
    completions = FakeCompletions([])
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions), sleep=lambda _: None
    )

    with pytest.raises(ValueError, match="Missing required source field"):
        translator.translate_one({"topic": "General", "category": "Other"})
    assert completions.calls == []


def test_transient_api_error_is_retried():
    completions = FakeCompletions([
        RuntimeError("temporary network error"),
        json.dumps({"meaning_vi": "ngân hàng", "needs_review": False, "review_reason": None}),
    ])
    sleeps = []
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions),
        max_retries=2, sleep=sleeps.append,
    )

    result = translator.translate_one({
        "word": "bank", "topic": "Money", "category": "Finance"
    })

    assert len(completions.calls) == 2
    assert sleeps == [1]
    assert result["meaning_vi"] == "ngân hàng"


def test_invalid_model_response_fails_after_configured_attempts():
    completions = FakeCompletions(["not-json", "still-not-json"])
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions),
        max_retries=2, sleep=lambda _: None,
    )

    with pytest.raises(RuntimeError, match="Translation failed after 2 attempts"):
        translator.translate_one({"word": "bank", "topic": "Money", "category": "Finance"})
    assert len(completions.calls) == 2


def test_zero_retries_is_rejected():
    with pytest.raises(ValueError, match="max_retries must be >= 1"):
        OpenAITranslator(model="test-model", client=fake_client(FakeCompletions([])), max_retries=0)



def test_prompt_requires_exact_translation_output_keys():
    completions = FakeCompletions([json.dumps({
        "meaning_vi": "tiếng be be của cừu",
        "needs_review": False,
        "review_reason": None,
    })])
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions), sleep=lambda _: None
    )

    translator.translate_one({"word": "baa", "topic": "Animals", "category": "Animal sounds"})

    messages = completions.calls[0]["messages"]
    system_prompt = messages[0]["content"]
    user_prompt = messages[1]["content"]
    assert '"meaning_vi"' in system_prompt
    assert '"needs_review"' in system_prompt
    assert '"review_reason"' in system_prompt
    assert 'không dùng "translation"' in system_prompt
    assert "Không được dùng khóa translation." in user_prompt


def test_translation_alias_is_rejected_by_strict_schema():
    completions = FakeCompletions([json.dumps({
        "translation": "tiếng be be của cừu",
        "needs_review": False,
    })])
    translator = OpenAITranslator(
        model="test-model", client=fake_client(completions),
        max_retries=1, sleep=lambda _: None,
    )

    with pytest.raises(RuntimeError, match="Translation failed after 1 attempts"):
        translator.translate_one({"word": "baa", "topic": "Animals", "category": "Animal sounds"})


def test_translation_captures_token_usage_and_cached_tokens():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            "meaning_vi": "ngân hàng", "needs_review": False, "review_reason": None
        })))],
        usage=SimpleNamespace(
            prompt_tokens=120, completion_tokens=18, total_tokens=138,
            prompt_tokens_details=SimpleNamespace(cached_tokens=40),
        ),
    )
    completions = SimpleNamespace(create=lambda **kwargs: response)
    translator = OpenAITranslator(
        model="gpt-6-luna",
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
    )

    result = translator.translate_one({"word": "bank", "topic": "Money", "category": "Finance"})

    assert result["translation_usage"] == {
        "prompt_tokens": 120, "completion_tokens": 18,
        "total_tokens": 138, "cached_tokens": 40,
    }


def test_translation_slice_selects_expected_source_rows(tmp_path):
    from manki_translation.translator import translate_vocabulary
    source_rows = [{"source_row_id": str(i), "word": f"word-{i}", "topic": "T", "category": "C"} for i in range(6)]
    source_path, output_path = tmp_path / "source.json", tmp_path / "output.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    class SliceTranslator:
        model = "test-model"
        def translate_one(self, row):
            return {"meaning_vi": f"nghĩa {row['word']}", "translation_status": "translated_unreviewed",
                    "translation_reviewed": False, "translation_review_reason": None, "translation_usage": {}}
    report = translate_vocabulary(source_path, output_path, SliceTranslator(),
                                  start_index=2, limit=2, checkpoint_interval=1)
    assert report["selected_entries"] == 2
    assert report["translated_this_run"] == 2
    output = json.loads(output_path.read_text(encoding="utf-8"))
    assert [r["source_row_id"] for r in output["entries"] if r.get("translation_status")] == ["2", "3"]


def test_translation_slice_selects_expected_source_rows(tmp_path):
    from manki_translation.translator import translate_vocabulary

    source_rows = [
        {"source_row_id": str(i), "word": f"word-{i}", "topic": "T", "category": "C"}
        for i in range(6)
    ]
    source_path = tmp_path / "source.json"
    output_path = tmp_path / "output.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")

    class SliceTranslator:
        model = "test-model"
        def translate_one(self, row):
            return {
                "meaning_vi": f"nghĩa {row['word']}",
                "translation_status": "translated_unreviewed",
                "translation_reviewed": False,
                "translation_review_reason": None,
                "translation_usage": {},
            }

    report = translate_vocabulary(
        source_path, output_path, SliceTranslator(), start_index=2, limit=2,
        checkpoint_interval=1,
    )
    assert report["selected_entries"] == 2
    assert report["translated_this_run"] == 2
    output = json.loads(output_path.read_text(encoding="utf-8"))
    assert [r["source_row_id"] for r in output["entries"] if r.get("translation_status")] == ["2", "3"]
