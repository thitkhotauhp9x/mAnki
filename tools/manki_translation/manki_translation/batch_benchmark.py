"""Small-sample cost benchmark: synchronous Chat Completions vs OpenAI Batch API."""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

from openai import OpenAI

from .models import TranslationOutput, translation_context
from .translator import OpenAITranslator, SYSTEM_PROMPT


def _request(record: dict[str, Any], model: str) -> dict[str, Any]:
    context = translation_context(record)
    if not context["word"]:
        raise ValueError("Missing required source field: word")
    prompt = (
        "Dịch từ/cụm từ sang tiếng Việt theo ngữ cảnh được cung cấp. "
        "Ưu tiên nghĩa thuộc Topic và Category; dùng POS và CEFR để tinh chỉnh. "
        "Không suy diễn thông tin ngoài ngữ cảnh. "
        "Chỉ trả JSON với đúng 3 khóa: meaning_vi, needs_review, review_reason. "
        "Không được dùng khóa translation.\n"
        + json.dumps(context, ensure_ascii=False)
    )
    return {
        "model": model,
        "reasoning_effort": "none",
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }


def _tokens(usage: Any) -> dict[str, int]:
    details = getattr(usage, "prompt_tokens_details", None)
    return {
        "input_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
        "cached_input_tokens": int(getattr(details, "cached_tokens", 0) or 0) if details else 0,
    }


def _cost(tokens: dict[str, int], input_rate: float, output_rate: float) -> float:
    uncached = max(0, tokens["input_tokens"] - tokens["cached_input_tokens"])
    return (
        uncached * input_rate / 1_000_000
        + tokens["cached_input_tokens"] * input_rate / 1_000_000
        + tokens["output_tokens"] * output_rate / 1_000_000
    )


def run_benchmark(
    input_path: Path,
    output_path: Path,
    *,
    limit: int,
    poll_interval: int = 20,
    timeout_seconds: int = 86400,
) -> dict[str, Any]:
    """Run both methods on the same deterministic sample and save auditable evidence."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    model = os.environ.get("AI_MODEL")
    if not model:
        raise ValueError("AI_MODEL is required")
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is required")
    input_rate = float(os.environ["OPENAI_INPUT_PRICE_PER_1M"])
    output_rate = float(os.environ["OPENAI_OUTPUT_PRICE_PER_1M"])

    source = json.loads(input_path.read_text(encoding="utf-8"))
    entries = source.get("entries")
    if not isinstance(entries, list) or len(entries) < limit:
        raise ValueError(f"Input must contain at least {limit} entries")
    sample = entries[:limit]
    ids = [str(row.get("source_row_id", "")) for row in sample]
    if any(not item for item in ids) or len(ids) != len(set(ids)):
        raise ValueError("Sample source_row_id values must be present and unique")

    client = OpenAI(api_key=api_key, timeout=120, max_retries=2)
    requests = [_request(row, model) for row in sample]

    # Synchronous baseline: same model, prompt, parameters and sample as Batch.
    sync_tokens = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0}
    sync_results: dict[str, dict] = {}
    sync_started = time.monotonic()
    for row, request in zip(sample, requests):
        response = client.chat.completions.create(**request)
        usage = _tokens(response.usage)
        for key in sync_tokens:
            sync_tokens[key] += usage[key]
        parsed = TranslationOutput.model_validate_json(response.choices[0].message.content or "")
        sync_results[str(row["source_row_id"])] = parsed.model_dump()
    sync_seconds = time.monotonic() - sync_started

    # Batch: one JSONL line per source row; custom_id is the immutable source identity.
    jsonl_path = output_path.with_suffix(".input.jsonl")
    with jsonl_path.open("w", encoding="utf-8") as stream:
        for row, request in zip(sample, requests):
            stream.write(json.dumps({
                "custom_id": str(row["source_row_id"]),
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": request,
            }, ensure_ascii=False) + "\n")

    uploaded = client.files.create(file=jsonl_path.open("rb"), purpose="batch")
    batch = client.batches.create(
        input_file_id=uploaded.id,
        endpoint="/v1/chat/completions",
        completion_window="24h",
        metadata={"project": "mAnki", "experiment": "openai-batch-cost-benchmark"},
    )
    started = time.monotonic()
    while batch.status not in {"completed", "failed", "expired", "cancelled"}:
        if time.monotonic() - started > timeout_seconds:
            raise TimeoutError(f"Batch {batch.id} did not finish within timeout")
        time.sleep(poll_interval)
        batch = client.batches.retrieve(batch.id)

    if batch.status != "completed" or not batch.output_file_id:
        raise RuntimeError(
            f"Batch {batch.id} ended with status={batch.status}; "
            f"errors={getattr(batch, 'errors', None)}"
        )

    output_file = client.files.content(batch.output_file_id)
    batch_output_path = output_path.with_suffix(".output.jsonl")
    batch_output_path.write_bytes(output_file.content)
    batch_tokens = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0}
    batch_results: dict[str, dict] = {}
    for line in batch_output_path.read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        custom_id = item["custom_id"]
        response = item.get("response") or {}
        body = response.get("body") or {}
        if response.get("status_code") != 200:
            continue
        usage = body.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        values = {
            "input_tokens": int(usage.get("prompt_tokens", 0)),
            "output_tokens": int(usage.get("completion_tokens", 0)),
            "cached_input_tokens": int(details.get("cached_tokens", 0)),
        }
        for key in batch_tokens:
            batch_tokens[key] += values[key]
        raw = body["choices"][0]["message"]["content"]
        batch_results[custom_id] = TranslationOutput.model_validate_json(raw).model_dump()

    matched = set(sync_results) & set(batch_results)
    exact_match = sum(sync_results[key]["meaning_vi"] == batch_results[key]["meaning_vi"] for key in matched)
    sync_cost = _cost(sync_tokens, input_rate, output_rate)
    batch_standard_cost = _cost(batch_tokens, input_rate, output_rate)
    report = {
        "experiment": "openai-batch-vs-synchronous",
        "model": model,
        "sample_size": len(sample),
        "batch_id": batch.id,
        "batch_status": batch.status,
        "sync": {
            **sync_tokens,
            "estimated_standard_cost_usd": round(sync_cost, 8),
            "elapsed_seconds": round(sync_seconds, 2),
        },
        "batch": {
            **batch_tokens,
            "estimated_standard_cost_usd": round(batch_standard_cost, 8),
            "estimated_batch_cost_usd": round(batch_standard_cost * 0.5, 8),
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "completed_results": len(batch_results),
        },
        "estimated_savings_usd": round(sync_cost - batch_standard_cost * 0.5, 8),
        "estimated_savings_percent": round((1 - (batch_standard_cost * 0.5 / sync_cost)) * 100, 2) if sync_cost else None,
        "quality_comparison": {
            "matched_source_rows": len(matched),
            "exact_meaning_match_count": exact_match,
            "exact_meaning_match_rate_percent": round(exact_match / len(matched) * 100, 2) if matched else None,
            "batch_missing_source_row_ids": sorted(set(ids) - set(batch_results)),
        },
        "pricing_assumption": {
            "input_usd_per_1m_tokens": input_rate,
            "output_usd_per_1m_tokens": output_rate,
            "batch_discount_percent": 50,
            "note": "Estimate from supplied model rates and API usage; verify against the model's current official pricing and billing."
        },
        "artifacts": {
            "batch_input_jsonl": str(jsonl_path),
            "batch_output_jsonl": str(batch_output_path),
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark OpenAI Batch API against synchronous translation")
    parser.add_argument("--input-json", type=Path, required=True)
    parser.add_argument("--output-report", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--poll-interval", type=int, default=20)
    args = parser.parse_args()
    report = run_benchmark(
        args.input_json, args.output_report, limit=args.limit,
        poll_interval=args.poll_interval,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
