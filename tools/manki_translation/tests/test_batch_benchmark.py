from __future__ import annotations

import json

from manki_translation.batch_benchmark import _cost, _request, _tokens


def test_request_uses_source_context_and_stable_schema():
    row = {
        "source_row_id": "row-1",
        "word": "bank",
        "part_of_speech": "noun",
        "topic": "Finance",
        "category": "Money",
        "cefr_level": "B1",
    }
    request = _request(row, "test-model")
    assert request["model"] == "test-model"
    assert request["response_format"] == {"type": "json_object"}
    assert "bank" in request["messages"][1]["content"]
    assert "Finance" in request["messages"][1]["content"]


def test_cost_uses_supplied_rates_and_usage():
    tokens = {"input_tokens": 1000, "output_tokens": 200, "cached_input_tokens": 0}
    assert _cost(tokens, 2.0, 8.0) == 0.0036


def test_tokens_extracts_cached_usage():
    class Details:
        cached_tokens = 25

    class Usage:
        prompt_tokens = 100
        completion_tokens = 20
        prompt_tokens_details = Details()

    assert _tokens(Usage()) == {
        "input_tokens": 100,
        "output_tokens": 20,
        "cached_input_tokens": 25,
    }
