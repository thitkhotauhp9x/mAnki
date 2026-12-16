from __future__ import annotations

import json

from manki_translation.extractor import OxfordExtractor
from manki_translation.models import ExtractionFailure, SourceWord


class FakeResponse:
    status_code = 200
    text = '<div class="entry"><span class="pos">verb</span><ol><li class="sense" id="s1"><span class="def">to leave</span></li></ol></div>'

    def raise_for_status(self) -> None:
        return None


class FakeSession:
    def __init__(self) -> None:
        self.headers = {}
        self.calls = []

    def get(self, url: str, timeout: float):
        self.calls.append((url, timeout))
        return FakeResponse()


def source(row_id: str) -> SourceWord:
    return SourceWord(
        source_row_id=row_id,
        word="abandon",
        part_of_speech="verb",
        word_url="https://www.oxfordlearnersdictionaries.com/definition/english/abandon_1",
    )


def test_extractor_writes_sense_jsonl_and_report(tmp_path) -> None:
    session = FakeSession()
    extractor = OxfordExtractor(session=session, delay=0)
    output = tmp_path / "senses.jsonl"
    report_path = tmp_path / "report.json"

    report = extractor.extract_many([source("row-1")], output, report_path)

    lines = [json.loads(line) for line in output.read_text().splitlines()]
    assert len(lines) == 1
    assert lines[0]["definition_en"] == "to leave"
    assert report["extracted_senses_this_run"] == 1
    assert json.loads(report_path.read_text())["processed_source_rows"] == 1
    assert len(session.calls) == 1


def test_extractor_resumes_without_duplicate_requests(tmp_path) -> None:
    session = FakeSession()
    extractor = OxfordExtractor(session=session, delay=0)
    output = tmp_path / "senses.jsonl"
    report = tmp_path / "report.json"

    extractor.extract_many([source("row-1")], output, report)
    extractor.extract_many([source("row-1")], output, report)

    assert len(session.calls) == 1
    assert len(output.read_text().splitlines()) == 1


def test_extractor_rejects_non_oxford_url_without_request(tmp_path) -> None:
    session = FakeSession()
    extractor = OxfordExtractor(session=session, delay=0)
    invalid = source("row-2").model_copy(update={"word_url": "https://example.com/definition/english/abandon"})
    result = extractor.extract_one(invalid)

    assert isinstance(result, ExtractionFailure)
    assert result.status == "http_error"
    assert session.calls == []
