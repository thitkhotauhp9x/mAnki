#!/usr/bin/env python3
"""Extract categorized Word Lists from Oxford Learner's Dictionaries Topic pages."""
import argparse
import csv
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = "https://www.oxfordlearnersdictionaries.com"
INDEX = BASE + "/topic/"


def clean(value):
    value = re.sub(r"\\s+", " ", value or "").strip()
    return re.sub(r"\\s*\\(\\s*see all\\s*\\)\\s*$", "", value, flags=re.I)


def parse_index(html):
    soup = BeautifulSoup(html, "html.parser")
    result, seen = [], set()
    for a in soup.select("a[href]"):
        label = clean(a.get_text(" ", strip=True))
        url = urljoin(INDEX, a.get("href", "").strip())
        if label and "/topic/category/" in urlparse(url).path and url not in seen:
            result.append({"topic": label, "topic_url": url})
            seen.add(url)
    return result


def parse_wordlists(html, topic):
    """Extract Word Lists and their Category from Oxford's category-box DOM."""
    soup = BeautifulSoup(html, "html.parser")
    rows, seen = [], set()
    boxes = soup.select("div.topic_list div.topic-box.topic-box-secondary")
    for box in boxes:
        heading = box.select_one("a.topic-box-secondary-heading")
        if heading is None:
            continue
        category = clean(heading.get_text(" ", strip=True))
        if not category:
            continue
        for a in box.select('div.l3 a[href*="sublist="]'):
            name = clean(a.get_text(" ", strip=True))
            url = urljoin(topic["topic_url"], a.get("href", "").strip())
            if not name or url in seen:
                continue
            seen.add(url)
            rows.append({
                "topic": topic["topic"],
                "category": category,
                "word_list": name,
                "url": url,
                "sublist_id": parse_qs(urlparse(url).query).get("sublist", [None])[0],
                "topic_url": topic["topic_url"],
                "extraction_status": "extracted",
                "http_status": None,
                "verification_status": "not_checked"
            })
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-dir", type=Path, default=Path("data/oxford-topics"))
    p.add_argument("--check-links", action="store_true")
    p.add_argument("--delay", type=float, default=0.6)
    p.add_argument("--timeout", type=float, default=25)
    args = p.parse_args()
    if args.delay < 0:
        p.error("--delay must be >= 0")
    session = requests.Session()
    session.headers["User-Agent"] = "mAnki-OxfordTopicCatalog/0.2 (educational; low-rate)"
    index_response = session.get(INDEX, timeout=args.timeout)
    index_response.raise_for_status()
    topics = parse_index(index_response.text)
    if not topics:
        raise SystemExit("No Oxford Topic category pages found")
    records = []
    for i, topic in enumerate(topics):
        print(f"[{i+1}/{len(topics)}] {topic['topic']}")
        response = session.get(topic["topic_url"], timeout=args.timeout)
        response.raise_for_status()
        topic_records = parse_wordlists(response.text, topic)
        if not topic_records:
            raise SystemExit(f"No categorized Word Lists found for Topic: {topic['topic']}")
        records.extend(topic_records)
        if i + 1 < len(topics):
            time.sleep(args.delay)
    if args.check_links:
        for i, row in enumerate(records):
            try:
                r = session.get(row["url"], timeout=args.timeout, allow_redirects=True, stream=True)
                row["http_status"] = r.status_code
                row["verification_status"] = "reachable" if r.status_code < 400 else "unreachable"
                r.close()
            except requests.RequestException:
                row["verification_status"] = "unreachable"
            if i + 1 < len(records):
                time.sleep(args.delay)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    records.sort(key=lambda x: (x["topic"].casefold(), x["category"].casefold(), x["word_list"].casefold()))
    payload = {
        "schema_version": "1.1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_index": INDEX,
        "topic_count": len(topics),
        "word_list_count": len(records),
        "category_count": len({(x["topic"], x["category"]) for x in records}),
        "records": records
    }
    (args.output_dir / "oxford_topic_wordlists.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8"
    )
    fields = [
        "topic", "category", "word_list", "url", "sublist_id", "topic_url",
        "extraction_status", "http_status", "verification_status"
    ]
    with (args.output_dir / "oxford_topic_wordlists.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    counts = Counter(x["topic"] for x in records)
    report = {
        "topic_count": len(topics),
        "expected_topic_count": 18,
        "topic_count_matches_expected": len(topics) == 18,
        "word_list_count": len(records),
        "category_count": len({(x["topic"], x["category"]) for x in records}),
        "category_missing_count": sum(not x["category"] for x in records),
        "per_topic_counts": dict(counts),
        "missing_sublist_id_count": sum(not x["sublist_id"] for x in records),
        "duplicate_url_count": len(records) - len({x["url"] for x in records}),
        "reachable_count": sum(x["verification_status"] == "reachable" for x in records),
        "unreachable_count": sum(x["verification_status"] == "unreachable" for x in records),
        "not_checked_count": sum(x["verification_status"] == "not_checked" for x in records)
    }
    (args.output_dir / "oxford_topic_catalog_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
