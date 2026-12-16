"""Conservative Oxford Learner's Dictionaries HTML extraction.

Only senses belonging to an entry whose part of speech matches the source
word-list row are returned. Missing POS is not guessed.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

from .models import ExtractionFailure, OxfordSense, SourceWord


def _normalise_pos(value: str | None) -> str:
    return re.sub(r"[^a-z]+", "", (value or "").casefold())


def _entry_pos(entry: Tag) -> str | None:
    node = entry.select_one(".pos")
    return node.get_text(" ", strip=True) if node else None


def _sense_nodes(entry: Tag) -> list[Tag]:
    # Current Oxford OALD markup places the POS/headword in div.entry and
    # the corresponding ol.senses_multiple as its next sibling.
    nodes = entry.select("li.sense")
    if not nodes:
        sense_list = entry.find_next_sibling("ol", class_="senses_multiple")
        if sense_list is not None:
            nodes = sense_list.select("li.sense")
    return [node for node in nodes if isinstance(node, Tag)]


def _definition_text(sense: Tag) -> str | None:
    node = sense.select_one(".def")
    if node is None:
        return None
    text = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
    return text or None


def _examples(sense: Tag) -> list[str]:
    values: list[str] = []
    for node in sense.select(".examples .x, .x"):
        # Avoid harvesting an example nested inside another example wrapper.
        if node.find_parent(class_="x") is not None:
            continue
        text = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if text and text not in values:
            values.append(text)
    return values


def parse_oxford_entry(html: str, source: SourceWord) -> list[OxfordSense] | ExtractionFailure:
    """Parse every sense for the matching POS; return a typed failure otherwise."""
    if not source.part_of_speech or not source.part_of_speech.strip():
        return ExtractionFailure(
            source_row_id=source.source_row_id,
            word=source.word,
            source_url=str(source.word_url),
            status="missing_pos",
            detail="POS is absent in the source Word List; refusing to guess the dictionary entry.",
        )

    soup = BeautifulSoup(html, "html.parser")
    # Restrict to the main dictionary entry area when present; related entries
    # elsewhere on the page must not be mixed into the requested headword.
    entries = soup.select("#entryContent .entry") or soup.select(".entry")
    if not entries:
        return ExtractionFailure(
            source_row_id=source.source_row_id,
            word=source.word,
            source_url=str(source.word_url),
            status="no_matching_entry",
            detail="No Oxford .entry container was found in the response.",
        )

    wanted_pos = _normalise_pos(source.part_of_speech)
    matching = [
        entry for entry in entries
        if _normalise_pos(_entry_pos(entry)) == wanted_pos
    ]
    if not matching:
        return ExtractionFailure(
            source_row_id=source.source_row_id,
            word=source.word,
            source_url=str(source.word_url),
            status="no_matching_entry",
            detail=f"No dictionary entry matched source POS {source.part_of_speech!r}.",
        )

    parsed: list[OxfordSense] = []
    sense_number = 0
    for entry_number, entry in enumerate(matching, start=1):
        for sense in _sense_nodes(entry):
            definition = _definition_text(sense)
            if not definition:
                continue
            sense_number += 1
            raw_id = sense.get("id") or sense.get("data-sense-id")
            sense_id = (
                str(raw_id).strip()
                if raw_id
                else f"{source.source_row_id}:entry-{entry_number}:sense-{sense_number}"
            )
            parsed.append(
                OxfordSense(
                    source_row_id=source.source_row_id,
                    sense_id=sense_id,
                    sense_index=sense_number,
                    word=source.word,
                    part_of_speech=source.part_of_speech.strip(),
                    definition_en=definition,
                    examples_en=_examples(sense),
                    source_url=source.word_url,
                )
            )

    if not parsed:
        return ExtractionFailure(
            source_row_id=source.source_row_id,
            word=source.word,
            source_url=str(source.word_url),
            status="no_definition",
            detail=f"Matched POS {source.part_of_speech!r}, but no definition nodes were found.",
        )
    return parsed


def is_oxford_dictionary_url(value: str) -> bool:
    """Validate provenance host/path before making a network request."""
    parsed = urlparse(value)
    return (
        parsed.scheme == "https"
        and parsed.hostname == "www.oxfordlearnersdictionaries.com"
        and parsed.path.startswith("/definition/english/")
    )
