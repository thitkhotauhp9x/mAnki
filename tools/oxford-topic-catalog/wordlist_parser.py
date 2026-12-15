"""Parse one Oxford Topic Word List from its scoped DOM rows."""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE_URL = "https://www.oxfordlearnersdictionaries.com"
SAFE_SUBLIST_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def parse_wordlist_html(html: str, sublist_id: str, word_list: dict | None = None) -> list[dict]:
    """Extract only li[data-{sublist_id}] rows; preserve separate POS entries."""
    if not SAFE_SUBLIST_ID.fullmatch(sublist_id or ""):
        raise ValueError(f"Unsafe sublist_id: {sublist_id!r}")

    soup = BeautifulSoup(html, "html.parser")
    rows = soup.select(f"li[data-{sublist_id}]")
    results = []
    for index, row in enumerate(rows, start=1):
        link = row.select_one('a[href*="/definition/english/"]')
        if link is None:
            continue
        uk_node = row.select_one(".sound.pron-uk")
        us_node = row.select_one(".sound.pron-us")
        cefr = row.select_one(".belong-to")
        pos = row.select_one(".pos")

        def audio_url(node, attr):
            value = node.get(attr) if node else None
            return urljoin(BASE_URL + "/", value) if value else None

        def audio_status(node):
            if node is None:
                return "not_provided"
            if not (node.get("data-src-mp3") or node.get("data-src-ogg")):
                return "extraction_failed"
            return "available"

        results.append({
            "topic": (word_list or {}).get("topic"),
            "category": (word_list or {}).get("category"),
            "word_list": (word_list or {}).get("word_list"),
            "sublist_id": sublist_id,
            "word_list_url": (word_list or {}).get("url"),
            "word": link.get_text(" ", strip=True) or None,
            "word_url": urljoin(BASE_URL + "/", link.get("href", "")),
            "part_of_speech": pos.get_text(" ", strip=True) if pos else None,
            "cefr_level": cefr.get_text(" ", strip=True).upper() if cefr else None,
            "audio_uk_mp3": audio_url(uk_node, "data-src-mp3"),
            "audio_uk_ogg": audio_url(uk_node, "data-src-ogg"),
            "audio_us_mp3": audio_url(us_node, "data-src-mp3"),
            "audio_us_ogg": audio_url(us_node, "data-src-ogg"),
            "audio_uk_status": audio_status(uk_node),
            "audio_us_status": audio_status(us_node),
            "source_row_id": row.get("id") or f"{sublist_id}:{index}",
        })
    return results
