from __future__ import annotations

import pytest
from pydantic import ValidationError

from manki_translation.models import SourceWord


def test_source_word_accepts_missing_optional_pos_and_audio() -> None:
    record = SourceWord(
        source_row_id="list:4",
        word="word",
        part_of_speech=None,
        word_url="https://www.oxfordlearnersdictionaries.com/definition/english/word",
    )
    assert record.part_of_speech is None
    assert record.audio_uk_mp3 is None


def test_source_word_rejects_missing_identity_or_invalid_url() -> None:
    with pytest.raises(ValidationError):
        SourceWord(
            source_row_id="",
            word="word",
            word_url="https://example.com/not-oxford",
        )
