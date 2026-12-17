from pydantic import ValidationError
import pytest

from manki_translation.models import TranslationOutput, translation_context


def test_translation_context_includes_source_dictionary_definition():
    assert translation_context({
        "word": "bank",
        "definition_en": "the land along the side of a river",
        "example_sentence_en": "They walked along the bank.",
        "part_of_speech": "noun",
        "topic": "Geography",
        "category": "Rivers",
        "cefr_level": "B1",
        "word_url": "ignored",
    }) == {
        "word": "bank",
        "definition_en": "the land along the side of a river",
        "example_sentence_en": "They walked along the bank.",
        "part_of_speech": "noun",
        "topic": "Geography",
        "category": "Rivers",
        "cefr_level": "B1",
    }


def test_missing_pos_is_not_inferred():
    assert translation_context({"word": "run", "topic": "Actions"})["part_of_speech"] is None


def test_translation_response_is_strict():
    with pytest.raises(ValidationError):
        TranslationOutput.model_validate({"meaning_vi": ""})
    with pytest.raises(ValidationError):
        TranslationOutput.model_validate({"meaning_vi": "nghĩa", "extra": "forbidden"})
