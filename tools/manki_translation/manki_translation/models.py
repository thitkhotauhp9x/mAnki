"""Typed contracts for context-aware Vietnamese vocabulary translation."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TranslationOutput(BaseModel):
    """Strict structured response expected from the translation model."""

    model_config = ConfigDict(extra="forbid")

    meaning_vi: str = Field(min_length=1)
    needs_review: bool = False
    review_reason: str | None = None


def translation_context(record: dict[str, Any]) -> dict[str, str | None]:
    """Select only source fields that provide lexical and semantic context."""
    def clean(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    return {
        "word": clean(record.get("word")),
        "definition_en": clean(record.get("definition_en")),
        "example_sentence_en": clean(record.get("example_sentence_en")),
        "part_of_speech": clean(record.get("part_of_speech")),
        "topic": clean(record.get("topic")),
        "category": clean(record.get("category")),
        "cefr_level": clean(record.get("cefr_level")),
    }
