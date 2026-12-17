"""Run a reproducible semantic evaluation against a curated gold dataset."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

from manki_translation.local_translator import LocalQwenTranslator

DEFAULT_DATASET = Path(__file__).parent / "datasets" / "gold_standard.json"


def normalize_text(value: str) -> str:
    """Normalize Vietnamese text for conservative phrase matching."""
    normalized = unicodedata.normalize("NFC", value).casefold()
    normalized = re.sub(r"[^\w\s]", " ", normalized, flags=re.UNICODE)
    return " ".join(normalized.split())


def score_meaning(meaning: str, case: dict[str, Any]) -> tuple[bool, str | None]:
    """Match model output against accepted gold phrases and forbidden meanings."""
    actual = normalize_text(meaning)
    for forbidden in case.get("must_not_contain", []):
        if normalize_text(forbidden) in actual:
            return False, f"Contains forbidden meaning: {forbidden}"
    accepted = [normalize_text(item) for item in case["accepted_meanings_vi"]]
    if any(item == actual or item in actual for item in accepted):
        return True, None
    return False, "No accepted gold phrase matched"


def load_dataset(path: Path) -> dict[str, Any]:
    """Load and validate the minimum gold dataset contract."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Gold dataset must contain a non-empty 'cases' array")
    seen: set[str] = set()
    required = ("id", "word", "part_of_speech", "definition_en", "accepted_meanings_vi")
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Every gold case must be an object")
        missing = [key for key in required if not case.get(key)]
        if missing:
            raise ValueError(f"Case is missing required fields {missing}: {case!r}")
        if case["id"] in seen:
            raise ValueError(f"Duplicate gold case id: {case['id']}")
        seen.add(case["id"])
    return payload


def evaluate(
    translator: Any,
    dataset: dict[str, Any],
    *,
    limit: int = 0,
) -> dict[str, Any]:
    """Evaluate model outputs and return a JSON-serializable report."""
    cases = dataset["cases"][:limit] if limit else dataset["cases"]
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    for case in cases:
        source = {
            key: case.get(key)
            for key in (
                "word",
                "part_of_speech",
                "definition_en",
                "example_sentence_en",
                "topic",
                "category",
                "cefr_level",
            )
        }
        item_started = time.perf_counter()
        try:
            output = translator.translate_one(source)
            meaning = output["meaning_vi"]
            passed, reason = score_meaning(meaning, case)
            status = output.get("translation_status")
            results.append(
                {
                    "case_id": case["id"],
                    "word": case["word"],
                    "part_of_speech": case["part_of_speech"],
                    "expected": case["accepted_meanings_vi"],
                    "actual": meaning,
                    "semantic_pass": passed,
                    "needs_review": status == "needs_review",
                    "translation_status": status,
                    "failure_reason": reason,
                    "duration_seconds": round(time.perf_counter() - item_started, 3),
                }
            )
        except Exception as exc:  # Report per-case failures and continue the benchmark.
            results.append(
                {
                    "case_id": case["id"],
                    "word": case["word"],
                    "part_of_speech": case["part_of_speech"],
                    "expected": case["accepted_meanings_vi"],
                    "actual": None,
                    "semantic_pass": False,
                    "needs_review": True,
                    "translation_status": "evaluation_error",
                    "failure_reason": f"{type(exc).__name__}: {exc}",
                    "duration_seconds": round(time.perf_counter() - item_started, 3),
                }
            )
    total = len(results)
    passed = sum(bool(item["semantic_pass"]) for item in results)
    review_count = sum(bool(item["needs_review"]) for item in results)
    return {
        "dataset_version": dataset.get("dataset_version"),
        "model": getattr(translator, "model", type(translator).__name__),
        "provider": getattr(translator, "provider", "unknown"),
        "total_cases": total,
        "semantic_pass": passed,
        "semantic_fail": total - passed,
        "semantic_accuracy": round(passed / total, 4) if total else 0.0,
        "needs_review": review_count,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the local mAnki translation model")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=Path("evaluation-report.json"))
    parser.add_argument("--model", default=None)
    parser.add_argument("--limit", type=int, default=0, help="Evaluate only the first N cases")
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be >= 0")

    try:
        dataset = load_dataset(args.dataset)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(f"Cannot load gold dataset: {exc}")

    translator = LocalQwenTranslator(model=args.model)
    try:
        report = evaluate(translator, dataset, limit=args.limit)
    finally:
        translator.close()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({key: value for key, value in report.items() if key != "results"}, indent=2))
    print(f"Detailed report: {args.output}")
    return 0 if report["semantic_fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
