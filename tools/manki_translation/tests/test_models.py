from pydantic import ValidationError
import pytest

from manki_translation.models import TranslationOutput, translation_context


def test_translation_context_uses_word_pos_topic_category_and_cefr():
    assert translation_context({
        "word": "bank", "part_of_speech": "noun", "topic": "Money",
        "category": "Finance", "cefr_level": "B1", "word_url": "ignored",
    }) == {
        "word": "bank", "part_of_speech": "noun", "topic": "Money",
        "category": "Finance", "cefr_level": "B1",
    }


def test_missing_pos_is_preserved_as_none_not_inferred():
    assert translation_context({"word": "run", "topic": "Actions"})["part_of_speech"] is None


def test_translation_output_requires_nonempty_meaning_and_forbids_extra_fields():
    with pytest.raises(ValidationError):
        TranslationOutput.model_validate({"meaning_vi": ""})
    with pytest.raises(ValidationError):
        TranslationOutput.model_validate({"meaning_vi": "nghĩa", "unexpected": True})
