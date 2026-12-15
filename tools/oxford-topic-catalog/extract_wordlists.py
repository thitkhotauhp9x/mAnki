#!/usr/bin/env python3
"""Extract Oxford Topic Word List entries using Playwright-rendered DOM."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

from wordlist_parser import parse_wordlist_html

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = ROOT / "data/oxford-topics/oxford_topic_wordlists.json"
DEFAULT_OUTPUT = ROOT / "data/oxford-vocabulary"
CSV_FIELDS = [
    "topic", "category", "word_list", "sublist_id", "word_list_url",
    "word", "part_of_speech", "cefr_level",
    "audio_uk_mp3", "audio_uk_ogg", "audio_us_mp3", "audio_us_ogg",
    "audio_uk_status", "audio_us_status", "word_url", "source_row_id",
]


def atomic_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def load_catalog(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload if isinstance(payload, list) else payload.get("records", [])
    if not isinstance(records, list):
        raise ValueError("Catalog must contain a records array")
    valid = []
    for item in records:
        sid = item.get("sublist_id")
        if sid and re.fullmatch(r"[A-Za-z0-9_-]+", sid):
            valid.append(item)
    return valid


def save_outputs(output_dir: Path, entries: list[dict], checkpoint: dict, expected: int, audio_url_checks=None):
    output_dir.mkdir(parents=True, exist_ok=True)
    atomic_json(output_dir / "vocabulary.json", {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "expected_wordlists": expected,
        "entry_count": len(entries),
        "entries": entries,
    })
    with (output_dir / "vocabulary.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(entries)
    atomic_json(output_dir / "checkpoint.json", checkpoint)
    missing = {
        field: sum(not row.get(field) for row in entries)
        for field in ("cefr_level", "audio_uk_mp3", "audio_uk_ogg", "audio_us_mp3", "audio_us_ogg")
    }
    audio_status_counts = {
        locale: {
            status: sum(row.get(f"audio_{locale}_status") == status for row in entries)
            for status in ("available", "not_provided", "extraction_failed")
        }
        for locale in ("uk", "us")
    }
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "expected_wordlists": expected,
        "processed_wordlists": len(checkpoint["processed_sublist_ids"]),
        "failed_wordlists": len(checkpoint["failed"]),
        "entry_count": len(entries),
        "missing_field_counts": missing,
        "audio_status_counts": audio_status_counts,
        "duplicate_word_url_count": len(entries) - len({x["word_url"] for x in entries}),
        "processed_sublist_ids": checkpoint["processed_sublist_ids"],
        "failed": checkpoint["failed"],
        "audio_urls_checked_for_http_or_playback": bool(audio_url_checks),
        "audio_url_checks": audio_url_checks or [],
    }
    atomic_json(output_dir / "extraction_report.json", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=0, help="Process only the first N lists (0 = all)")
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--timeout", type=int, default=90000)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--check-audio-sample", type=int, default=0, help="Check HTTP status for the first N unique audio URLs (0 = disabled)")
    args = parser.parse_args()
    if args.limit < 0 or args.delay < 0 or args.retries < 1 or args.check_audio_sample < 0:
        parser.error("--limit, --delay and --check-audio-sample must be >= 0; --retries must be >= 1")
    if not args.catalog.is_file():
        raise SystemExit(f"Catalog not found: {args.catalog}")

    lists = load_catalog(args.catalog)
    if args.limit:
        lists = lists[:args.limit]
    if not lists:
        raise SystemExit("No valid Word Lists found in catalog")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = args.output_dir / "checkpoint.json"
    data_path = args.output_dir / "vocabulary.json"
    if args.no_resume:
        checkpoint = {"processed_sublist_ids": [], "failed": []}
        entries = []
    else:
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8")) if checkpoint_path.exists() else {"processed_sublist_ids": [], "failed": []}
        entries = json.loads(data_path.read_text(encoding="utf-8")).get("entries", []) if data_path.exists() else []
    processed = set(checkpoint["processed_sublist_ids"])
    checkpoint.setdefault("failed", [])
    failures_by_id = {x["sublist_id"]: x for x in checkpoint["failed"]}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        try:
            for index, item in enumerate(lists, start=1):
                sid = item["sublist_id"]
                if sid in processed:
                    continue
                print(f"[{index}/{len(lists)}] {item.get('word_list')} ({sid})", flush=True)
                last_error = None
                for attempt in range(1, args.retries + 1):
                    try:
                        response = page.goto(item["url"], wait_until="domcontentloaded", timeout=args.timeout)
                        if response is None or response.status >= 400:
                            raise RuntimeError(f"HTTP status: {response.status if response else 'no response'}")
                        page.wait_for_function(
                            """(id) => {
                              const rows = [...document.querySelectorAll('li[data-' + id + ']')];
                              return rows.length > 0 && rows.some(row =>
                                row.querySelector('a[href*="/definition/english/"]'));
                            }""",
                            arg=sid, timeout=args.timeout,
                        )
                        html = page.content()
                        found = parse_wordlist_html(html, sid, item)
                        if not found:
                            raise RuntimeError("Scoped Word List DOM returned zero parseable entries")
                        entries.extend(found)
                        processed.add(sid)
                        failures_by_id.pop(sid, None)
                        checkpoint = {
                            "processed_sublist_ids": sorted(processed),
                            "failed": list(failures_by_id.values()),
                            "last_completed_sublist_id": sid,
                        }
                        save_outputs(args.output_dir, entries, checkpoint, len(lists))
                        print(f"  entries={len(found)} total={len(entries)}", flush=True)
                        last_error = None
                        break
                    except (Exception,) as exc:
                        last_error = f"{type(exc).__name__}: {exc}"
                        if attempt < args.retries:
                            time.sleep(min(2 ** (attempt - 1), 8))
                if last_error:
                    failures_by_id[sid] = {
                        "sublist_id": sid, "word_list": item.get("word_list"),
                        "url": item["url"], "error": last_error,
                    }
                    checkpoint = {
                        "processed_sublist_ids": sorted(processed),
                        "failed": list(failures_by_id.values()),
                        "last_failed_sublist_id": sid,
                    }
                    save_outputs(args.output_dir, entries, checkpoint, len(lists))
                    print(f"  FAILED: {last_error}", file=sys.stderr, flush=True)
                time.sleep(args.delay)
        finally:
            browser.close()

    audio_url_checks = []
    if args.check_audio_sample:
        seen_audio_urls = []
        seen = set()
        for row in entries:
            for field in ("audio_uk_mp3", "audio_uk_ogg", "audio_us_mp3", "audio_us_ogg"):
                url = row.get(field)
                if url and url not in seen:
                    seen.add(url)
                    seen_audio_urls.append({"field": field, "url": url})
        session = requests.Session()
        session.headers.update({
            "User-Agent": "mAnki-OxfordAudioCheck/1.0 (educational; low-rate)",
            "Range": "bytes=0-0",
        })
        for item in seen_audio_urls[:args.check_audio_sample]:
            try:
                response = session.get(item["url"], timeout=15, stream=True)
                audio_url_checks.append({
                    **item, "http_status": response.status_code,
                    "status": "reachable" if response.status_code < 400 else "unreachable",
                })
                response.close()
            except requests.RequestException as exc:
                audio_url_checks.append({
                    **item, "http_status": None, "status": "request_failed",
                    "error": f"{type(exc).__name__}: {exc}",
                })
        session.close()

    save_outputs(args.output_dir, entries, {
        "processed_sublist_ids": sorted(processed),
        "failed": list(failures_by_id.values()),
    }, len(lists), audio_url_checks)
    print(f"Done: {len(processed)}/{len(lists)} lists; {len(entries)} entries; {len(failures_by_id)} failed.")
    if failures_by_id:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
