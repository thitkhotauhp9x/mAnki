"""Rate-limited, resumable Oxford definition extraction."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Iterable

import requests

from .models import ExtractionFailure, OxfordSense, SourceWord
from .oxford import is_oxford_dictionary_url, parse_oxford_entry


class OxfordExtractor:
    def __init__(
        self,
        *,
        timeout: float = 30,
        retries: int = 3,
        delay: float = 1.0,
        session: requests.Session | None = None,
    ) -> None:
        if timeout <= 0 or retries < 1 or delay < 0:
            raise ValueError("timeout must be > 0, retries >= 1 and delay >= 0")
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        self.session = session or requests.Session()
        self.session.headers.setdefault(
            "User-Agent", "mAnki-OxfordDefinitionExtractor/0.1 (educational; low-rate)"
        )

    def extract_one(self, source: SourceWord) -> list[OxfordSense] | ExtractionFailure:
        url = str(source.word_url)
        if not is_oxford_dictionary_url(url):
            return ExtractionFailure(
                source_row_id=source.source_row_id,
                word=source.word,
                source_url=url,
                status="http_error",
                detail="Refusing to fetch a URL outside the Oxford Learner's Dictionaries definition path.",
            )

        last_error = "Unknown request error"
        for attempt in range(self.retries):
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                return parse_oxford_entry(response.text, source)
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt + 1 < self.retries:
                    time.sleep(min(2**attempt, 8))
        return ExtractionFailure(
            source_row_id=source.source_row_id,
            word=source.word,
            source_url=url,
            status="http_error",
            detail=last_error,
        )

    def extract_many(
        self, records: Iterable[SourceWord], output_jsonl: Path, report_json: Path
    ) -> dict:
        output_jsonl.parent.mkdir(parents=True, exist_ok=True)
        processed: set[str] = set()
        if output_jsonl.exists():
            with output_jsonl.open(encoding="utf-8") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    if item.get("extraction_status") == "extracted":
                        processed.add(item["source_row_id"])

        extracted_count = 0
        failure_count = 0
        with output_jsonl.open("a", encoding="utf-8") as stream:
            for record in records:
                if record.source_row_id in processed:
                    continue
                result = self.extract_one(record)
                items = result if isinstance(result, list) else [result]
                for item in items:
                    stream.write(item.model_dump_json() + "\n")
                stream.flush()
                if isinstance(result, list):
                    extracted_count += len(result)
                else:
                    failure_count += 1
                # Only successful extraction is a durable checkpoint. Failure
                # records remain in the audit trail but are retried next run.
                if isinstance(result, list):
                    processed.add(record.source_row_id)
                time.sleep(self.delay)

        report = {
            "processed_source_rows": len(processed),
            "extracted_senses_this_run": extracted_count,
            "failed_source_rows_this_run": failure_count,
            "output_jsonl": str(output_jsonl),
            "resume_key": "source_row_id",
        }
        report_json.parent.mkdir(parents=True, exist_ok=True)
        report_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report
