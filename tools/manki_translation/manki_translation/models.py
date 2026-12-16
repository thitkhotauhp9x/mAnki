"""Typed data contracts for Oxford extraction and AI enrichment."""
from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


class SourceWord(BaseModel):
    """One source word-list row. Missing POS is intentionally not inferred."""

    model_config = ConfigDict(extra="forbid")

    source_row_id: str = Field(min_length=1)
    word: str = Field(min_length=1)
    part_of_speech: str | None = None
    cefr_level: str | None = None
    topic: str | None = None
    category: str | None = None
    word_url: HttpUrl
    audio_uk_mp3: HttpUrl | None = None
    audio_uk_ogg: HttpUrl | None = None
    audio_us_mp3: HttpUrl | None = None
    audio_us_ogg: HttpUrl | None = None

    @field_validator("word_url")
    @classmethod
    def require_oxford_definition_url(cls, value: HttpUrl) -> HttpUrl:
        parsed = urlsplit(str(value))
        if (
            parsed.scheme != "https"
            or parsed.hostname != "www.oxfordlearnersdictionaries.com"
            or not parsed.path.startswith("/definition/english/")
        ):
            raise ValueError("word_url must be an Oxford Learner's Dictionaries English definition URL")
        return value


class OxfordSense(BaseModel):
    """A definition and its examples, extracted from one Oxford sense."""

    model_config = ConfigDict(extra="forbid")

    source_row_id: str = Field(min_length=1)
    sense_id: str = Field(min_length=1)
    sense_index: int = Field(ge=1)
    word: str = Field(min_length=1)
    part_of_speech: str = Field(min_length=1)
    definition_en: str = Field(min_length=1)
    examples_en: list[str] = Field(default_factory=list)
    source_url: HttpUrl
    extraction_status: Literal["extracted"] = "extracted"


class ExtractedWord(BaseModel):
    """Atomic successful extraction: every sense for one source row in one record."""

    model_config = ConfigDict(extra="forbid")

    source_row_id: str = Field(min_length=1)
    word: str = Field(min_length=1)
    source_url: HttpUrl
    extraction_status: Literal["extracted"] = "extracted"
    senses: list[OxfordSense] = Field(min_length=1)

    @model_validator(mode="after")
    def senses_belong_to_source_row(self) -> "ExtractedWord":
        for sense in self.senses:
            if (
                sense.source_row_id != self.source_row_id
                or sense.word != self.word
                or sense.source_url != self.source_url
            ):
                raise ValueError("Every sense must belong to the enclosing source row")
        return self


class ExtractionFailure(BaseModel):
    source_row_id: str
    word: str
    source_url: str
    status: Literal[
        "missing_pos",
        "no_matching_entry",
        "no_definition",
        "http_error",
        "parse_error",
    ]
    detail: str


class TranslationResult(BaseModel):
    """AI output is separate from source text and is never treated as reviewed."""

    model_config = ConfigDict(extra="forbid")

    source_row_id: str
    sense_id: str
    meaning_en: str
    meaning_vi: str
    explanation_vi: str
    examples_en: list[str] = Field(default_factory=list)
    examples_vi: list[str] = Field(default_factory=list)
    translation_status: Literal["translated_unreviewed"] = "translated_unreviewed"
    validation_status: Literal["pending", "passed", "needs_review"] = "pending"
    translation_model: str
    translation_source: HttpUrl
    translation_reviewed: bool = False
