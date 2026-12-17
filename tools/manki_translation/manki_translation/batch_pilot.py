"""Run a deliberately small, isolated OpenAI Batch API translation pilot."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from openai import OpenAI
from pydantic import ValidationError

from .models import TranslationOutput, translation_context
from .quality import PRESERVED_FIELDS
from .translator import SYSTEM_PROMPT, _context_hash


def _read_payload(path: Path, label: str) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
        raise ValueError(f"{label} must contain an entries array")
    return payload


def _index_rows(rows: list[dict[str, Any]], label: str) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"{label}[{index}] must be an object")
        value = row.get("source_row_id")
        if value is None or not str(value).strip():
            raise ValueError(f"{label}[{index}] is missing source_row_id")
        key = str(value)
        if key in indexed:
            raise ValueError(f"{label} contains duplicate source_row_id: {key}")
        indexed[key] = row
    return indexed


def select_pending(
    source_rows: list[dict[str, Any]],
    checkpoint_rows: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """Select source-order rows without any non-empty Vietnamese translation."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    checkpoint = _index_rows(checkpoint_rows, "checkpoint")
    _index_rows(source_rows, "source")
    pending: list[dict[str, Any]] = []
    for row in source_rows:
        previous = checkpoint.get(str(row["source_row_id"]))
        meaning = previous.get("meaning_vi") if previous else None
        if isinstance(meaning, str) and meaning.strip():
            continue
        pending.append(row)
        if len(pending) == limit:
            break
    if len(pending) != limit:
        raise ValueError(f"Expected {limit} untranslated records, found {len(pending)}")
    return pending


def _custom_id(row_id: str) -> str:
    digest = hashlib.sha256(row_id.encode("utf-8")).hexdigest()[:24]
    return f"manki-m1-{digest}"


def _request_line(row: dict[str, Any], model: str) -> dict[str, Any]:
    context = translation_context(row)
    if not context["word"]:
        raise ValueError(f"Missing word for {row['source_row_id']}")
    prompt = (
        "Dịch từ/cụm từ sang tiếng Việt theo ngữ cảnh được cung cấp. "
        "Ưu tiên nghĩa thuộc Topic và Category; dùng POS và CEFR để tinh chỉnh. "
        "Không suy diễn thông tin ngoài ngữ cảnh. "
        "Chỉ trả JSON với đúng 3 khóa: meaning_vi, needs_review, review_reason. "
        "Không được dùng khóa translation.\n"
        + json.dumps(context, ensure_ascii=False)
    )
    return {
        "custom_id": _custom_id(str(row["source_row_id"])),
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": {
            "model": model,
            "reasoning_effort": "none",
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        },
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _parse_output_line(
    line: dict[str, Any],
    rows_by_custom_id: dict[str, dict[str, Any]],
    model: str,
) -> dict[str, Any]:
    custom_id = line.get("custom_id")
    source = rows_by_custom_id.get(str(custom_id))
    if source is None:
        raise ValueError(f"Unknown custom_id in Batch output: {custom_id}")
    response = line.get("response") or {}
    if response.get("status_code") != 200:
        raise ValueError(
            f"Batch request {custom_id} returned HTTP {response.get('status_code')}"
        )
    body = response.get("body") or {}
    choices = body.get("choices") or []
    if not choices:
        raise ValueError(f"Batch request {custom_id} returned no choices")
    raw = (choices[0].get("message") or {}).get("content")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"Batch request {custom_id} returned empty content")
    result = TranslationOutput.model_validate_json(raw)
    usage = body.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    details = usage.get("prompt_tokens_details") or {}
    return {
        **source,
        "meaning_vi": result.meaning_vi.strip(),
        "translation_status": (
            "needs_review" if result.needs_review else "translated_unreviewed"
        ),
        "translation_model": model,
        "translation_reviewed": False,
        "translation_review_reason": result.review_reason,
        "translation_usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": int(
                usage.get("total_tokens") or prompt_tokens + completion_tokens
            ),
            "cached_tokens": int(details.get("cached_tokens") or 0),
        },
        "translation_source_hash": _context_hash(source),
    }


def run_pilot(
    source_path: Path,
    checkpoint_path: Path,
    output_path: Path,
    manifest_path: Path,
    *,
    limit: int = 10,
    poll_seconds: int = 20,
    timeout_seconds: int = 7200,
) -> dict[str, Any]:
    """Submit one Batch, wait for completion, validate results, and write isolated output."""
    model = os.getenv("AI_MODEL", "").strip()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not model:
        raise ValueError("AI_MODEL secret is required")
    if not api_key:
        raise ValueError("OPENAI_API_KEY secret is required")
    if os.getenv("AI_BASE_URL", "").strip():
        raise ValueError(
            "Batch API pilot requires the official OpenAI API endpoint; "
            "AI_BASE_URL must be unset"
        )

    source_payload = _read_payload(source_path, "source")
    checkpoint_payload = _read_payload(checkpoint_path, "checkpoint")
    source_rows = source_payload["entries"]
    checkpoint_rows = checkpoint_payload["entries"]
    if len(source_rows) != 30_731:
        raise ValueError(f"Expected 30731 source records, got {len(source_rows)}")
    if checkpoint_payload.get("translated_record_count") != len(checkpoint_rows):
        raise ValueError("Checkpoint translated_record_count does not match entries")

    selected = select_pending(source_rows, checkpoint_rows, limit)
    selected_by_custom_id = {
        _custom_id(str(row["source_row_id"])): row for row in selected
    }
    if len(selected_by_custom_id) != limit:
        raise ValueError("Generated custom_id values are not unique")

    input_path = output_path.with_name("m1-input.jsonl")
    with input_path.open("w", encoding="utf-8") as stream:
        for row in selected:
            stream.write(
                json.dumps(_request_line(row, model), ensure_ascii=False) + "\n"
            )

    manifest: dict[str, Any] = {
        "pilot": "M1",
        "requested_records": limit,
        "model": model,
        "source_count": len(source_rows),
        "checkpoint_count": len(checkpoint_rows),
        "selected_source_row_ids": [
            str(row["source_row_id"]) for row in selected
        ],
        "custom_ids": list(selected_by_custom_id),
        "batch_id": None,
        "status": "prepared",
        "checkpoint_modified": False,
    }
    _write_json(manifest_path, manifest)

    client = OpenAI(api_key=api_key, max_retries=2, timeout=60)
    with input_path.open("rb") as stream:
        uploaded = client.files.create(file=stream, purpose="batch")
    batch = client.batches.create(
        input_file_id=uploaded.id,
        endpoint="/v1/chat/completions",
        completion_window="24h",
        metadata={"project": "mAnki", "milestone": "M1", "records": str(limit)},
    )
    manifest.update({
        "input_file_id": uploaded.id,
        "batch_id": batch.id,
        "status": batch.status,
    })
    _write_json(manifest_path, manifest)

    deadline = time.monotonic() + timeout_seconds
    while batch.status not in {"completed", "failed", "expired", "cancelled"}:
        if time.monotonic() >= deadline:
            manifest["status"] = "poll_timeout"
            _write_json(manifest_path, manifest)
            raise TimeoutError(
                f"Batch {batch.id} is still {batch.status}; preserve batch_id for collection"
            )
        time.sleep(poll_seconds)
        batch = client.batches.retrieve(batch.id)
        manifest["status"] = batch.status
        _write_json(manifest_path, manifest)

    manifest.update({
        "status": batch.status,
        "request_counts": (
            batch.request_counts.model_dump()
            if batch.request_counts is not None else None
        ),
        "output_file_id": batch.output_file_id,
        "error_file_id": batch.error_file_id,
    })
    _write_json(manifest_path, manifest)

    if batch.output_file_id:
        content = client.files.content(batch.output_file_id)
        raw_output = content.content.decode("utf-8")
        output_lines = [
            json.loads(line) for line in raw_output.splitlines() if line.strip()
        ]
    else:
        output_lines = []

    if batch.error_file_id:
        content = client.files.content(batch.error_file_id)
        error_path = output_path.with_name("m1-errors.jsonl")
        error_path.write_bytes(content.content)

    if batch.status != "completed":
        raise RuntimeError(f"Batch finished with status {batch.status}")

    translated = [
        _parse_output_line(line, selected_by_custom_id, model)
        for line in output_lines
    ]
    translated_by_id = _index_rows(translated, "Batch output")
    expected_ids = {str(row["source_row_id"]) for row in selected}
    if set(translated_by_id) != expected_ids:
        missing = sorted(expected_ids - set(translated_by_id))
        extra = sorted(set(translated_by_id) - expected_ids)
        raise ValueError(f"Batch output identity mismatch; missing={missing}, extra={extra}")

    source_by_id = _index_rows(selected, "selected source")
    for row_id, result in translated_by_id.items():
        original = source_by_id[row_id]
        for field in PRESERVED_FIELDS:
            if result.get(field) != original.get(field):
                raise ValueError(f"Source field {field} changed for {row_id}")
        if not isinstance(result.get("meaning_vi"), str) or not result["meaning_vi"].strip():
            raise ValueError(f"Empty Vietnamese translation for {row_id}")
        if result.get("translation_source_hash") != _context_hash(original):
            raise ValueError(f"Source hash mismatch for {row_id}")

    ordered = [translated_by_id[str(row["source_row_id"])] for row in selected]
    _write_json(output_path, {
        "schema_version": 1,
        "pilot": "M1",
        "model": model,
        "entries": ordered,
    })

    prompt_tokens = sum(row["translation_usage"]["prompt_tokens"] for row in ordered)
    completion_tokens = sum(
        row["translation_usage"]["completion_tokens"] for row in ordered
    )
    report = {
        "pilot": "M1",
        "batch_id": batch.id,
        "batch_status": batch.status,
        "requested": limit,
        "returned": len(ordered),
        "unique_source_ids": len(translated_by_id),
        "failed": 0,
        "needs_review": sum(
            row["translation_status"] == "needs_review" for row in ordered
        ),
        "translated_unreviewed": sum(
            row["translation_status"] == "translated_unreviewed" for row in ordered
        ),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "checkpoint_modified": False,
        "source_fields_preserved": True,
        "source_hashes_valid": True,
    }
    _write_json(manifest_path.with_name("m1-report.json"), report)

    # Prove every pilot row is now excluded by the same non-empty-meaning rule.
    resumed_index = _index_rows(checkpoint_rows, "resumed checkpoint")
    resumed_index.update(_index_rows(ordered, "pilot output"))
    skipped_pilot_ids = [
        row_id for row_id in expected_ids
        if isinstance(resumed_index.get(row_id, {}).get("meaning_vi"), str)
        and resumed_index[row_id]["meaning_vi"].strip()
    ]
    if len(skipped_pilot_ids) != limit:
        raise AssertionError(
            f"Idempotency check skipped {len(skipped_pilot_ids)}/{limit} pilot rows"
        )
    report["idempotency_skipped"] = len(skipped_pilot_ids)
    report["idempotency_passed"] = True
    _write_json(manifest_path.with_name("m1-report.json"), report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--poll-seconds", type=int, default=20)
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    args = parser.parse_args()
    report = run_pilot(
        args.source,
        args.checkpoint,
        args.output,
        args.manifest,
        limit=args.limit,
        poll_seconds=args.poll_seconds,
        timeout_seconds=args.timeout_seconds,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
