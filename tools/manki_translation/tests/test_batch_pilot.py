import pytest

from manki_translation.batch_pilot import _custom_id, _request_line, select_pending


def _row(row_id: str, meaning: str | None = None) -> dict:
    row = {
        "source_row_id": row_id,
        "word": f"word-{row_id}",
        "topic": "General",
        "category": "Vocabulary",
        "part_of_speech": "noun",
        "cefr_level": "B1",
    }
    if meaning is not None:
        row["meaning_vi"] = meaning
    return row


def test_select_pending_skips_every_non_empty_translation():
    source = [_row("one"), _row("two"), _row("three"), _row("four")]
    checkpoint = [
        {**_row("one"), "meaning_vi": "một", "translation_status": "translated_unreviewed"},
        {**_row("two"), "meaning_vi": "hai", "translation_status": "needs_review"},
        {**_row("three"), "meaning_vi": "   ", "translation_status": "translation_failed"},
    ]

    selected = select_pending(source, checkpoint, limit=2)

    assert [row["source_row_id"] for row in selected] == ["three", "four"]


def test_select_pending_rejects_duplicate_source_ids():
    with pytest.raises(ValueError, match="duplicate source_row_id"):
        select_pending([_row("same"), _row("same")], [], limit=1)


def test_select_pending_requires_exact_pilot_size():
    with pytest.raises(ValueError, match="Expected 2 untranslated records, found 1"):
        select_pending([_row("one")], [], limit=2)


def test_custom_ids_are_deterministic_and_unique_for_distinct_ids():
    assert _custom_id("row-1") == _custom_id("row-1")
    assert _custom_id("row-1") != _custom_id("row-2")


def test_batch_request_uses_translation_context_and_chat_completions():
    row = _row("row-1")
    request = _request_line(row, "test-model")

    assert request["custom_id"] == _custom_id("row-1")
    assert request["method"] == "POST"
    assert request["url"] == "/v1/chat/completions"
    assert request["body"]["model"] == "test-model"
    assert request["body"]["response_format"] == {"type": "json_object"}
    prompt = request["body"]["messages"][1]["content"]
    assert '"topic": "General"' in prompt
    assert '"part_of_speech": "noun"' in prompt
