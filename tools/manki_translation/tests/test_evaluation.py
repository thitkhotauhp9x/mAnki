"""Unit tests for the local translation evaluation harness."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from evaluation.run_evaluation import evaluate, load_dataset, score_meaning


def test_score_meaning_accepts_gold_phrase() -> None:
    case = {
        "accepted_meanings_vi": ["tiếng be be", "tiếng cừu kêu"],
        "must_not_contain": ["bầu trời", "cười"],
    }
    assert score_meaning("Tiếng be be", case) == (True, None)


@pytest.mark.parametrize("wrong", ["bầu trời", "cười", "một nghĩa không liên quan"])
def test_score_meaning_rejects_wrong_translation(wrong: str) -> None:
    case = {
        "accepted_meanings_vi": ["tiếng be be"],
        "must_not_contain": ["bầu trời", "cười"],
    }
    passed, reason = score_meaning(wrong, case)
    assert passed is False
    assert reason


def test_load_dataset_rejects_duplicate_ids(tmp_path: Path) -> None:
    path = tmp_path / "gold.json"
    path.write_text(
        json.dumps(
            {
                "cases": [
                    {"id": "same", "word": "x", "part_of_speech": "noun",
                     "definition_en": "definition", "accepted_meanings_vi": ["x"]},
                    {"id": "same", "word": "y", "part_of_speech": "noun",
                     "definition_en": "definition", "accepted_meanings_vi": ["y"]},
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate"):
        load_dataset(path)


class FakeTranslator:
    model = "fake-model"
    provider = "local"

    def translate_one(self, record: dict[str, Any]) -> dict[str, Any]:
        assert record["definition_en"]
        return {
            "meaning_vi": "tiếng be be",
            "translation_status": "translated_unreviewed",
        }


def test_evaluate_reports_semantic_accuracy() -> None:
    dataset = {
        "dataset_version": "test",
        "cases": [
            {
                "id": "baa-noun",
                "word": "baa",
                "part_of_speech": "noun",
                "definition_en": "the sound made by a sheep",
                "accepted_meanings_vi": ["tiếng be be"],
            }
        ],
    }
    report = evaluate(FakeTranslator(), dataset)
    assert report["total_cases"] == 1
    assert report["semantic_pass"] == 1
    assert report["semantic_accuracy"] == 1.0
