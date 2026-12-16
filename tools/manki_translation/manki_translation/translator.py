"""Translate existing vocabulary JSON directly; no Oxford scraping."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from openai import OpenAI
from pydantic import ValidationError

from .models import TranslationOutput, translation_context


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
        sleep=time.sleep,
    ) -> None:
        if max_retries < 1:
            raise ValueError("max_retries must be >= 1")
        self.model = model or os.getenv("AI_MODEL")
        if not self.model:
            raise ValueError("AI_MODEL must be configured")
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

    def translate_one(self, record: dict) -> dict:
        context = translation_context(record)
        if not context["word"]:
            raise ValueError("Missing required source field: word")

        prompt = (
            "Dịch từ/cụm từ sang tiếng Việt theo ngữ cảnh được cung cấp. "
            "Ưu tiên nghĩa thuộc Topic và Category; dùng POS và CEFR để tinh chỉnh. "
            "Không suy diễn thông tin ngoài ngữ cảnh. "
            "Chỉ trả JSON với đúng 3 khóa: meaning_vi, needs_review, review_reason. "
            "Không được dùng khóa translation.\\n"
            + json.dumps(context, ensure_ascii=False)
        )
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    reasoning_effort="none",
                    temperature=0.2,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                )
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
                }
            except (ValidationError, ValueError, IndexError, AttributeError) as exc:
                last_error = exc
            except Exception as exc:
                last_error = exc

            if attempt + 1 < self.max_retries:
                self.sleep(min(2**attempt, 8))

        raise RuntimeError(
            f"Translation failed after {self.max_retries} attempts: {last_error}"
        ) from last_error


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


def translate_vocabulary(
    input_path: Path,
    output_path: Path,
    translator,
    *,
    limit: int = 0,
    retry_failed: bool = False,
) -> dict:
    """Translate source entries into a separate resumable output file."""
    if limit < 0:
        raise ValueError("limit must be >= 0")

    source = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(source, dict) or not isinstance(source.get("entries"), list):
        raise ValueError("Input JSON must contain an entries array")

    source_by_id = _index_entries(source["entries"], label="Input entries")
    if output_path.exists():
        output = json.loads(output_path.read_text(encoding="utf-8"))
        if not isinstance(output, dict) or not isinstance(output.get("entries"), list):
            raise ValueError("Output JSON must contain an entries array")
        output_by_id = _index_entries(output["entries"], label="Output entries")
    else:
        output = json.loads(json.dumps(source))
        output_by_id = dict(source_by_id)

    rows = source["entries"][:limit] if limit else source["entries"]
    translated = 0
    skipped = 0
    failures: list[dict[str, str]] = []
    source_order = {
        str(row["source_row_id"]): index
        for index, row in enumerate(source["entries"])
    }

    for source_row in rows:
        row_id = str(source_row["source_row_id"])
        previous = output_by_id.get(row_id, {})
        context_json = json.dumps(
            translation_context(source_row), ensure_ascii=False, sort_keys=True
        )
        source_hash = hashlib.sha256(context_json.encode("utf-8")).hexdigest()
        previous_hash = previous.get("translation_source_hash")
        status = previous.get("translation_status")

        # Refresh source metadata. A context change invalidates the old translation.
        current = {**previous, **source_row}
        output_by_id[row_id] = current
        context_unchanged = previous_hash == source_hash

        if context_unchanged and status in {"translated_unreviewed", "needs_review"}:
            skipped += 1
            continue
        if context_unchanged and status == "translation_failed" and not retry_failed:
            skipped += 1
            continue

        try:
            output_by_id[row_id] = {
                **current,
                **translator.translate_one(source_row),
                "translation_source_hash": source_hash,
            }
            translated += 1
        except Exception as exc:
            output_by_id[row_id] = {
                **current,
                "meaning_vi": None,
                "translation_status": "translation_failed",
                "translation_model": getattr(translator, "model", None),
                "translation_reviewed": False,
                "translation_review_reason": None,
                "translation_source_hash": source_hash,
                "translation_error": f"{type(exc).__name__}: {exc}",
            }
            failures.append({
                "source_row_id": row_id,
                "word": str(source_row.get("word", "")),
                "error": output_by_id[row_id]["translation_error"],
            })

        output["entries"] = sorted(
            output_by_id.values(),
            key=lambda row: source_order.get(str(row.get("source_row_id")), 10**12),
        )
        output["translation"] = {
            "provider": "openai",
            "model": getattr(translator, "model", None),
            "translated_count": sum(
                row.get("translation_status") == "translated_unreviewed"
                for row in output["entries"]
            ),
            "needs_review_count": sum(
                row.get("translation_status") == "needs_review"
                for row in output["entries"]
            ),
            "failed_count": sum(
                row.get("translation_status") == "translation_failed"
                for row in output["entries"]
            ),
        }
        _atomic_write(output_path, output)

    if not output_path.exists():
        output["entries"] = list(output_by_id.values())
        output["translation"] = {
            "provider": "openai",
            "model": getattr(translator, "model", None),
            "translated_count": 0,
            "needs_review_count": 0,
            "failed_count": 0,
        }
        _atomic_write(output_path, output)

    return {
        "source_entries": len(source["entries"]),
        "selected_entries": len(rows),
        "translated_this_run": translated,
        "skipped_existing": skipped,
        "failed_this_run": len(failures),
        "needs_review_total": sum(
            row.get("translation_status") == "needs_review"
            for row in output["entries"]
        ),
        "output": str(output_path),
        "failures": failures,
    }
