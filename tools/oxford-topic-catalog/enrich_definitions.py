"""Enrich Oxford vocabulary rows with source dictionary definitions.

The original corpus is never modified in place. Output is written atomically,
and a JSONL cache allows safe resume after interruption.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup


USER_AGENT = "mAnki-OxfordDefinitionEnricher/1.0 (educational; low-rate)"
TIMEOUT = 30


def parse_dictionary_entry(html: str) -> dict[str, Any]:
    """Extract definition and example text from Oxford sense markup."""
    soup = BeautifulSoup(html, "html.parser")
    senses = soup.select("li.sense")
    if not senses:
        senses = soup.select(".sense")
    definitions: list[str] = []
    examples: list[str] = []
    for sense in senses:
        definition = sense.select_one(".def")
        if definition:
            value = definition.get_text(" ", strip=True)
            if value and value not in definitions:
                definitions.append(value)
        for node in sense.select(".x"):
            value = node.get_text(" ", strip=True)
            if value and value not in examples:
                examples.append(value)
    if not definitions:
        # Some Oxford pages expose the definition outside an li.sense wrapper.
        for node in soup.select(".def"):
            value = node.get_text(" ", strip=True)
            if value and value not in definitions:
                definitions.append(value)
    return {
        "definition_en": " ; ".join(definitions) or None,
        "example_sentence_en": " ; ".join(examples) or None,
    }


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load_cache(path: Path) -> dict[str, dict]:
    cache: dict[str, dict] = {}
    if not path.exists():
        return cache
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid cache JSONL at line {number}") from exc
        if row.get("word_url"):
            cache[row["word_url"]] = row
    return cache


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("definition-cache.jsonl"))
    parser.add_argument("--limit", type=int, default=0, help="0 means all rows")
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--timeout", type=int, default=TIMEOUT)
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()
    if args.limit < 0 or args.delay < 0 or args.retries < 1:
        parser.error("--limit and --delay must be >= 0; --retries must be >= 1")
    if args.input.resolve() == args.output.resolve():
        parser.error("Input and output must be different files; source is never overwritten")

    source = json.loads(args.input.read_text(encoding="utf-8"))
    entries = source.get("entries")
    if not isinstance(entries, list):
        raise ValueError("Input JSON must contain an entries array")
    cache = load_cache(args.cache)
    unique_urls = list(dict.fromkeys(
        row.get("word_url") for row in entries if row.get("word_url")
    ))
    if args.limit:
        unique_urls = unique_urls[:args.limit]

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    failures: list[dict[str, str]] = []
    for index, url in enumerate(unique_urls, 1):
        if url in cache and cache[url].get("definition_en"):
            continue
        error = None
        for attempt in range(args.retries):
            try:
                response = session.get(url, timeout=args.timeout)
                response.raise_for_status()
                extracted = parse_dictionary_entry(response.text)
                cache[url] = {"word_url": url, **extracted}
                with args.cache.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(cache[url], ensure_ascii=False) + "\n")
                if not extracted["definition_en"]:
                    error = "No definition node found on dictionary page"
                break
            except requests.RequestException as exc:
                error = f"{type(exc).__name__}: {exc}"
                if attempt + 1 < args.retries:
                    time.sleep(min(2 ** attempt, 8))
        if error:
            failures.append({"word_url": url, "error": error})
        print(f"[{index}/{len(unique_urls)}] {url} {'OK' if url in cache and cache[url].get('definition_en') else 'MISSING'}", flush=True)
        time.sleep(args.delay)

    enriched = []
    missing = 0
    for row in entries:
        details = cache.get(row.get("word_url"), {})
        updated = {**row, **details}
        if not updated.get("definition_en"):
            missing += 1
        enriched.append(updated)
    payload = {**source, "entries": enriched, "definition_enrichment": {
        "unique_word_urls": len(unique_urls),
        "cached_or_fetched_urls": sum(bool(cache.get(url, {}).get("definition_en")) for url in unique_urls),
        "missing_definition_rows": missing,
        "failed_urls": failures,
    }}
    atomic_json(args.output, payload)
    session.close()
    print(json.dumps(payload["definition_enrichment"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
