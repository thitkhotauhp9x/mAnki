from __future__ import annotations

from pathlib import Path

from manki_translation.models import ExtractionFailure, SourceWord
from manki_translation.oxford import is_oxford_dictionary_url, parse_oxford_entry


FIXTURE = Path(__file__).parent / "fixtures" / "oxford-entry.html"


def source(pos: str | None = "verb") -> SourceWord:
    return SourceWord(
        source_row_id="food:1",
        word="abandon",
        part_of_speech=pos,
        word_url="https://www.oxfordlearnersdictionaries.com/definition/english/abandon_1",
    )


def test_fixture_uses_oxford_sibling_sense_list_layout() -> None:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(FIXTURE.read_text(encoding="utf-8"), "html.parser")
    entry = soup.select_one("#entryContent > .entry")
    assert entry is not None
    assert entry.select("li.sense") == []
    assert entry.find_next_sibling("ol", class_="senses_multiple") is not None


def test_extracts_all_senses_for_matching_pos_only() -> None:
    result = parse_oxford_entry(FIXTURE.read_text(encoding="utf-8"), source())
    assert isinstance(result, list)
    assert len(result) == 2
    assert result[0].definition_en == "to leave somebody, especially somebody you are responsible for"
    assert result[0].examples_en == ["The baby had been abandoned by its mother."]
    assert result[1].definition_en == "to leave a thing or place, especially because it is impossible or dangerous to stay"
    assert result[0].part_of_speech == "verb"


def test_extracts_only_the_requested_part_of_speech() -> None:
    result = parse_oxford_entry(FIXTURE.read_text(encoding="utf-8"), source("noun"))
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0].part_of_speech == "noun"
    assert result[0].definition_en == "a complete lack of care or control"
    assert all(item.part_of_speech == "noun" for item in result)


def test_missing_pos_is_not_inferred() -> None:
    result = parse_oxford_entry(FIXTURE.read_text(encoding="utf-8"), source(None))
    assert isinstance(result, ExtractionFailure)
    assert result.status == "missing_pos"


def test_no_definitions_is_a_failure_not_an_empty_success() -> None:
    html = '<div class="entry"><span class="pos">verb</span><ol><li class="sense"></li></ol></div>'
    result = parse_oxford_entry(html, source())
    assert isinstance(result, ExtractionFailure)
    assert result.status == "no_definition"


def test_only_trusted_oxford_definition_urls_are_accepted() -> None:
    assert is_oxford_dictionary_url(
        "https://www.oxfordlearnersdictionaries.com/definition/english/abandon_1"
    )
    assert not is_oxford_dictionary_url("http://www.oxfordlearnersdictionaries.com/definition/english/abandon_1")
    assert not is_oxford_dictionary_url("https://example.com/definition/english/abandon_1")
