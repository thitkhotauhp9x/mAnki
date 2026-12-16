"""Translate existing vocabulary JSON with resumable JSONL journaling."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, cast

from openai import APIError, OpenAI
from pydantic import ValidationError

from .models import TranslationOutput, translation_context


class TranslationError(RuntimeError):
    """Translation failure carrying token usage from completed API attempts."""

    def __init__(self, message: str, usage: dict[str, int]) -> None:
        super().__init__(message)
        self.usage = usage


SYSTEM_PROMPT = """Bạn là chuyên gia từ vựng tiếng Anh và biên dịch Anh-Việt.
Hãy chọn nghĩa tiếng Việt phù hợp nhất dựa trên Word, Topic, Category, POS và CEFR.
Topic và Category là ngữ cảnh ngữ nghĩa chính; POS và CEFR tinh chỉnh lựa chọn.
Không tra cứu web, không tạo định nghĩa tiếng Anh hay ví dụ không có trong nguồn.
Không suy đoán POS còn thiếu. Nếu ngữ cảnh vẫn chưa đủ để chọn một nghĩa đáng tin cậy,
đặt needs_review=true và nêu lý do ngắn gọn. Nghĩa tiếng Việt phải tự nhiên, chính xác,
ngắn gọn.

BẮT BUỘC trả về một JSON object với đúng các khóa sau, không thêm khóa khác:
{
  "meaning_vi": "nghĩa tiếng Việt",
  "needs_review": false,
  "review_reason": null
}
Quy tắc:
- Dùng chính xác khóa "meaning_vi", tuyệt đối không dùng "translation".
- "meaning_vi" phải là chuỗi không rỗng.
- "needs_review" phải là boolean true hoặc false.
- "review_reason" là chuỗi ngắn khi needs_review=true; nếu không thì null hoặc chuỗi rỗng.
- Không đặt JSON trong Markdown fence và không thêm văn bản bên ngoài JSON."""


def _usage_from_response(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cached_tokens": 0}
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", prompt + completion) or 0)
    details = getattr(usage, "prompt_tokens_details", None)
    cached = int(getattr(details, "cached_tokens", 0) or 0) if details else 0
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "cached_tokens": cached,
    }


def _add_usage(left: dict[str, int], right: dict[str, int]) -> dict[str, int]:
    return {key: int(left.get(key, 0)) + int(right.get(key, 0)) for key in (
        "prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens"
    )}


class OpenAITranslator:
    def __init__(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 60,
        max_retries: int = 3,
        client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_retries < 1:
            raise ValueError("max_retries must be >= 1")
        configured_model = model or os.getenv("AI_MODEL")
        if not configured_model:
            raise ValueError("AI_MODEL must be configured")
        self.model = configured_model
        key = api_key or os.getenv("OPENAI_API_KEY")
        if client is None and not key:
            raise ValueError("Set OPENAI_API_KEY before translation")
        self.client = client or OpenAI(
            api_key=key,
            base_url=base_url or os.getenv("AI_BASE_URL") or None,
            timeout=timeout,
            max_retries=0,
        )
        self.max_retries = max_retries
        self.sleep = sleep

    def close(self) -> None:
        """Close the SDK client when it supports explicit cleanup."""
        close = getattr(self.client, "close", None)
        if callable(close):
            close()

    def translate_one(self, record: dict) -> dict:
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
        last_error: Exception | None = None
        usage_total = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cached_tokens": 0,
        }
        for attempt in range(self.max_retries):
            try:
                request = {
                    "model": self.model,
                    "reasoning_effort": "none",
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                }
                response = self.client.chat.completions.create(**cast(Any, request))
                usage_total = _add_usage(usage_total, _usage_from_response(response))
                raw = response.choices[0].message.content
                if not raw:
                    raise ValueError("Empty model response")
                result = TranslationOutput.model_validate_json(raw)
                return {
                    "meaning_vi": result.meaning_vi.strip(),
                    "translation_status": (
                        "needs_review" if result.needs_review else "translated_unreviewed"
                    ),
                    "translation_model": self.model,
                    "translation_reviewed": False,
                    "translation_review_reason": result.review_reason,
                    "translation_usage": usage_total,
                }
            except (ValidationError, ValueError, IndexError, AttributeError) as exc:
                last_error = exc
            except (APIError, RuntimeError) as exc:
                # Retry transient SDK and runtime adapter errors with bounded backoff.
                last_error = exc

            if attempt + 1 < self.max_retries:
                self.sleep(min(2**attempt, 8))

        error = TranslationError(
            f"Translation failed after {self.max_retries} attempts: {last_error}",
            usage_total,
        )
        raise error from last_error


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _journal_path(output_path: Path) -> Path:
    return output_path.with_name(output_path.name + ".journal.jsonl")


def _read_journal(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    records: list[dict] = []
    valid_bytes = 0
    for index, encoded_line in enumerate(lines):
        try:
            line = encoded_line.decode("utf-8").strip()
            record = json.loads(line) if line else None
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            if index == len(lines) - 1:
                # Remove a torn final append before accepting new journal records.
                with path.open("r+b") as stream:
                    stream.truncate(valid_bytes)
                    stream.flush()
                    os.fsync(stream.fileno())
                break
            raise ValueError(f"Corrupt translation journal at line {index + 1}") from exc
        if not line:
            valid_bytes += len(encoded_line)
            continue
        if not isinstance(record, dict) or not record.get("source_row_id"):
            raise ValueError(f"Invalid translation journal record at line {index + 1}")
        records.append(record)
        valid_bytes += len(encoded_line)
    return records


def _append_journal(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        if size:
            stream.seek(-1, os.SEEK_END)
            if stream.read(1) != b"\n":
                stream.seek(0, os.SEEK_END)
                stream.write(b"\n")
        stream.seek(0, os.SEEK_END)
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())


def _clear_journal(path: Path) -> None:
    if not path.exists():
        return
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _index_entries(entries: list[dict], *, label: str) -> dict[str, dict]:
    indexed: dict[str, dict] = {}
    for index, row in enumerate(entries):
        if not isinstance(row, dict):
            raise ValueError(f"{label}[{index}] must be a JSON object")
        source_id = row.get("source_row_id")
        if source_id is None or not str(source_id).strip():
            raise ValueError(f"{label}[{index}] is missing source_row_id")
        key = str(source_id)
        if key in indexed:
            raise ValueError(f"{label} contains duplicate source_row_id: {key}")
        indexed[key] = row
    return indexed


def _usage_totals(entries: list[dict]) -> dict[str, int]:
    total = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cached_tokens": 0}
    for row in entries:
        total = _add_usage(total, row.get("translation_usage") or {})
    return total


def _build_output(source: dict, output_by_id: dict[str, dict], translator: Any) -> dict:
    source_ids = {str(row["source_row_id"]) for row in source["entries"]}
    ordered = [output_by_id[str(row["source_row_id"])] for row in source["entries"]]
    ordered.extend(row for key, row in output_by_id.items() if key not in source_ids)
    usage = _usage_totals(ordered)
    return {
        **source,
        "entries": ordered,
        "translation": {
            "provider": getattr(translator, "provider", "openai"),
            "model": getattr(translator, "model", None),
            "translated_count": sum(
                row.get("translation_status") == "translated_unreviewed"
                for row in ordered
            ),
            "needs_review_count": sum(
                row.get("translation_status") == "needs_review"
                for row in ordered
            ),
            "failed_count": sum(
                row.get("translation_status") == "translation_failed"
                for row in ordered
            ),
            "usage": usage,
        },
    }


@dataclass(frozen=True)
class _TranslationRun:
    source: dict
    rows: list[dict]
    output_by_id: dict[str, dict]
    translator: Any
    journal: Path
    output_path: Path
    options: tuple[int, bool]


@dataclass(frozen=True)
class _TranslationStats:
    translated: int
    skipped: int
    failed: int
    checkpoint_count: int
    run_usage: dict[str, int]
    failures: list[dict[str, str]]


def _context_hash(row: dict) -> str:
    return hashlib.sha256(json.dumps(
        translation_context(row), ensure_ascii=False, sort_keys=True
    ).encode("utf-8")).hexdigest()


def _load_translation_state(
    input_path: Path, output_path: Path
) -> tuple[dict, dict[str, dict], Path]:
    source = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(source, dict) or not isinstance(source.get("entries"), list):
        raise ValueError("Input JSON must contain an entries array")
    source_by_id = _index_entries(source["entries"], label="Input entries")
    if output_path.exists():
        output = json.loads(output_path.read_text(encoding="utf-8"))
        if not isinstance(output, dict) or not isinstance(output.get("entries"), list):
            raise ValueError("Output JSON must contain an entries array")
        existing = _index_entries(output["entries"], label="Output entries")
        output_by_id = {
            key: {**row, **existing.get(key, {})} for key, row in source_by_id.items()
        }
        output_by_id.update({
            key: row for key, row in existing.items() if key not in output_by_id
        })
    else:
        output_by_id = {key: dict(row) for key, row in source_by_id.items()}
    journal = _journal_path(output_path)
    for record in _read_journal(journal):
        row_id = str(record["source_row_id"])
        source_row = source_by_id.get(row_id)
        if source_row is None or record.get("source_hash") != _context_hash(source_row):
            continue
        if isinstance(record.get("result"), dict):
            output_by_id[row_id] = {
                **output_by_id.get(row_id, source_row), **record["result"]
            }
    return source, output_by_id, journal


def _should_skip_translation(
    previous: dict, source_hash: str, retry_failed: bool
) -> bool:
    same_context = previous.get("translation_source_hash") == source_hash
    status = previous.get("translation_status")
    if same_context and status in {"translated_unreviewed", "needs_review"}:
        return True
    return same_context and status == "translation_failed" and not retry_failed


def _build_failed_translation(
    source_row: dict,
    current: dict,
    source_hash: str,
    translator: Any,
    error: Exception,
) -> tuple[dict, dict[str, int], dict[str, str]]:
    usage = getattr(error, "usage", {}) or {}
    error_text = f"{type(error).__name__}: {error}"
    updated = {
        **current,
        "meaning_vi": None,
        "translation_status": "translation_failed",
        "translation_model": getattr(translator, "model", None),
        "translation_reviewed": False,
        "translation_review_reason": None,
        "translation_usage": usage,
        "translation_source_hash": source_hash,
        "translation_error": error_text,
    }
    failure = {
        "source_row_id": str(source_row["source_row_id"]),
        "word": str(source_row.get("word", "")),
        "error": error_text,
    }
    return updated, usage, failure


def _translate_one_row(
    source_row: dict,
    output_by_id: dict[str, dict],
    translator: Any,
    retry_failed: bool,
) -> tuple[dict | None, str, dict[str, int], dict[str, str] | None]:
    row_id = str(source_row["source_row_id"])
    source_hash = _context_hash(source_row)
    previous = output_by_id.get(row_id, {})
    current = {**previous, **source_row}
    if _should_skip_translation(previous, source_hash, retry_failed):
        return None, "skipped", {}, None
    try:
        result = translator.translate_one(source_row)
    except (
        TranslationError, RuntimeError, ValueError, OSError, TypeError, KeyError, IndexError
    ) as exc:
        updated, usage, failure = _build_failed_translation(
            source_row, current, source_hash, translator, exc
        )
        return updated, "failed", usage, failure
    updated = {**current, **result, "translation_source_hash": source_hash}
    return updated, "translated", result.get("translation_usage") or {}, None


@dataclass(slots=True)
class _TranslationRun:
    source: dict[str, Any]
    rows: list[dict]
    output_by_id: dict[str, dict]
    translator: Any
    journal: Path
    output_path: Path
    options: tuple[int, bool]


@dataclass(slots=True)
class _TranslationStats:
    translated: int = 0
    skipped: int = 0
    failed: int = 0
    checkpoint_count: int = 0
    run_usage: dict[str, int] = field(default_factory=lambda: {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cached_tokens": 0,
    })
    failures: list[dict[str, str]] = field(default_factory=list)
    pending: int = 0


@dataclass
class _TranslationRun:
    source: dict
    rows: list[dict]
    output_by_id: dict[str, dict]
    translator: Any
    journal: Path
    output_path: Path
    options: tuple[int, bool]


@dataclass
class _TranslationStats:
    translated: int = 0
    skipped: int = 0
    failed: int = 0
    checkpoint_count: int = 0
    pending: int = 0
    run_usage: dict[str, int] = field(default_factory=lambda: {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cached_tokens": 0,
    })
    failures: list[dict[str, str]] = field(default_factory=list)


def _write_translation_checkpoint(run: _TranslationRun, stats: _TranslationStats) -> None:
    payload = _build_output(run.source, run.output_by_id, run.translator)
    _atomic_write(run.output_path, payload)
    _clear_journal(run.journal)
    stats.pending = 0
    stats.checkpoint_count += 1


def _record_translation(
    run: _TranslationRun, stats: _TranslationStats, source_row: dict
) -> None:
    updated, outcome, usage, failure = _translate_one_row(
        source_row, run.output_by_id, run.translator, run.options[1]
    )
    if outcome == "skipped":
        stats.skipped += 1
        return
    stats.run_usage = _add_usage(stats.run_usage, usage)
    if outcome == "translated":
        stats.translated += 1
    else:
        stats.failed += 1
        if failure is not None:
            stats.failures.append(failure)
    if updated is None:
        raise RuntimeError("Translation outcome did not include an updated row")
    row_id = str(source_row["source_row_id"])
    run.output_by_id[row_id] = updated
    _append_journal(run.journal, {
        "source_row_id": row_id,
        "source_hash": updated["translation_source_hash"],
        "result": updated,
    })
    stats.pending += 1
    if stats.pending >= run.options[0]:
        _write_translation_checkpoint(run, stats)


def _translate_rows(run: _TranslationRun) -> _TranslationStats:
    stats = _TranslationStats()
    for source_row in run.rows:
        _record_translation(run, stats, source_row)
    journal_has_data = run.journal.exists() and run.journal.stat().st_size > 0
    if stats.pending or not run.output_path.exists() or journal_has_data:
        _write_translation_checkpoint(run, stats)
    return stats


def _translation_cost(model: str | None, usage: dict[str, int]) -> float | None:
    if model != "gpt-6-luna":
        return None
    return round(
        (usage["prompt_tokens"] - usage["cached_tokens"]) * 0.10 / 1_000_000
        + usage["cached_tokens"] * 0.01 / 1_000_000
        + usage["completion_tokens"] * 0.50 / 1_000_000,
        8,
    )


def _translation_report(run: _TranslationRun, stats: _TranslationStats) -> dict[str, Any]:
    model = getattr(run.translator, "model", None)
    usage = stats.run_usage
    pricing_note = (
        "Standard gpt-6-luna rates: $0.10/1M uncached input, "
        "$0.01/1M cached input, and $0.50/1M output tokens."
        if model == "gpt-6-luna"
        else "No price estimate: model pricing is not configured."
    )
    return {
        "source_entries": len(run.source["entries"]),
        "selected_entries": len(run.rows),
        "translated_this_run": stats.translated,
        "skipped_existing": stats.skipped,
        "failed_this_run": stats.failed,
        "needs_review_total": sum(
            row.get("translation_status") == "needs_review"
            for row in run.output_by_id.values()
        ),
        "token_usage_this_run": usage,
        "estimated_cost_usd_this_run": _translation_cost(model, usage),
        "pricing_note": pricing_note,
        "checkpoint_interval": run.options[0],
        "checkpoints_written": stats.checkpoint_count,
        "journal_path": str(run.journal),
        "output": str(run.output_path),
        "failures": stats.failures,
    }


def translate_vocabulary(
    input_path: Path,
    output_path: Path,
    translator: Any,
    *,
    limit: int = 0,
    start_index: int = 0,
    retry_failed: bool = False,
    checkpoint_interval: int = 100,
) -> dict:
    """Translate source entries using an append-only journal and periodic atomic checkpoints."""
    if limit < 0:
        raise ValueError("limit must be >= 0")
    if start_index < 0:
        raise ValueError("start_index must be >= 0")
    if checkpoint_interval < 1:
        raise ValueError("checkpoint_interval must be >= 1")
    source, output_by_id, journal = _load_translation_state(input_path, output_path)
    selected = (
        source["entries"][start_index:start_index + limit]
        if limit
        else source["entries"][start_index:]
    )
    run = _TranslationRun(
        source=source,
        rows=selected,
        output_by_id=output_by_id,
        translator=translator,
        journal=journal,
        output_path=output_path,
        options=(checkpoint_interval, retry_failed),
    )
    progress = _translate_rows(
        run.source,
        run.rows,
        output_by_id=run.output_by_id,
        translator=run.translator,
        journal=run.journal,
        output_path=run.output_path,
        checkpoint_interval=run.options[0],
        retry_failed=run.options[1],
    )
    stats = _TranslationStats(**progress)
    return _translation_report(run, stats)
