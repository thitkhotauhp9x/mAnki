from __future__ import annotations

import csv

from manki_translation.cli import _load_source_csv


def test_csv_empty_optional_fields_are_normalized_to_none(tmp_path) -> None:
    path = tmp_path / "source.csv"
    fields = [
        "source_row_id", "word", "part_of_speech", "cefr_level",
        "topic", "category", "word_url", "audio_uk_mp3",
        "audio_uk_ogg", "audio_us_mp3", "audio_us_ogg", "word_list",
        "sublist_id", "word_list_url", "audio_uk_status", "audio_us_status",
        "source_url",
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "source_row_id": "list:1",
            "word": "abandon",
            "part_of_speech": "",
            "cefr_level": "",
            "topic": "Actions",
            "category": "Movement",
            "word_url": "https://www.oxfordlearnersdictionaries.com/definition/english/abandon_1",
            "audio_uk_mp3": "",
            "audio_uk_ogg": "",
            "audio_us_mp3": "",
            "audio_us_ogg": "",
            "word_list": "Common words",
            "sublist_id": "123",
            "word_list_url": "https://www.oxfordlearnersdictionaries.com/wordlists/",
            "audio_uk_status": "missing",
            "audio_us_status": "missing",
            "source_url": "https://www.oxfordlearnersdictionaries.com/wordlists/",
        })

    records = _load_source_csv(path)
    assert len(records) == 1
    assert records[0].part_of_speech is None
    assert records[0].audio_uk_mp3 is None
