"""Command-line entry point for the mAnki translation pipeline."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from pydantic import ValidationError

from .extractor import OxfordExtractor
from .models import SourceWord


def _load_source_csv(path: Path, limit: int = 0) -> list[SourceWord]:
    records: list[SourceWord] = []
    optional_fields = {
        "part_of_speech", "cefr_level", "topic", "category",
        "audio_uk_mp3", "audio_uk_ogg", "audio_us_mp3", "audio_us_ogg",
    }
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            # CSV represents null optional fields as empty strings; normalize
            # those to None before strict Pydantic validation.
            # The source CSV contains additional catalog/audio-status columns.
            # This extractor intentionally consumes only its declared contract.
            normalized = {
                key: (None if key in optional_fields and value == "" else value)
                for key, value in row.items()
                if key in SourceWord.model_fields
            }
            try:
                records.append(SourceWord.model_validate(normalized))
            except ValidationError as exc:
                raise ValueError(
                    f"Invalid source row {row.get('source_row_id', '<unknown>')}: {exc}"
                ) from exc
            if limit and len(records) >= limit:
                break
    return records


def main() -> None:
    parser = argparse.ArgumentParser(prog="manki-translation")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract", help="Extract Oxford English definitions by POS")
    extract.add_argument("--input-csv", type=Path, required=True)
    extract.add_argument("--output-jsonl", type=Path, default=Path("build/oxford-senses.jsonl"))
    extract.add_argument("--report", type=Path, default=Path("build/extraction-report.json"))
    extract.add_argument("--limit", type=int, default=0)
    extract.add_argument("--timeout", type=float, default=30)
    extract.add_argument("--retries", type=int, default=3)
    extract.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args()

    if args.limit < 0:
        parser.error("--limit must be >= 0")
    if args.command == "extract":
        records = _load_source_csv(args.input_csv, args.limit)
        extractor = OxfordExtractor(
            timeout=args.timeout, retries=args.retries, delay=args.delay
        )
        report = extractor.extract_many(records, args.output_jsonl, args.report)
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
