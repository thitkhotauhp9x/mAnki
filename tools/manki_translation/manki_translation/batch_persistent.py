"""Resumable 500-record OpenAI Batch translation with durable per-row persistence."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from openai import OpenAI

from .batch_pilot import (
    _custom_id,
    _index_rows,
    _parse_output_line,
    _read_payload,
    _request_line,
)
from .quality import PRESERVED_FIELDS
from .translator import _context_hash


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _append_journal(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    with path.open("ab") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())


def _read_journal(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    records: list[dict[str, Any]] = []
    valid_bytes = 0
    for index, line in enumerate(lines):
        try:
            item = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            if index != len(lines) - 1:
                raise ValueError(f"Corrupt journal at line {index + 1}") from exc
            with path.open("r+b") as stream:
                stream.truncate(valid_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            break
        if not isinstance(item, dict) or not isinstance(item.get("result"), dict):
            raise ValueError(f"Invalid journal record at line {index + 1}")
        records.append(item)
        valid_bytes += len(line)
    return records


def _persist_one(
    checkpoint_path: Path,
    journal_path: Path,
    checkpoint: dict[str, Any],
    source_by_id: dict[str, dict[str, Any]],
    result: dict[str, Any],
) -> None:
    row_id = str(result["source_row_id"])
    source = source_by_id.get(row_id)
    if source is None:
        raise ValueError(f"Unknown source_row_id: {row_id}")
    if result.get("translation_source_hash") != _context_hash(source):
        raise ValueError(f"Source context hash mismatch: {row_id}")
    for field in PRESERVED_FIELDS:
        if result.get(field) != source.get(field):
            raise ValueError(f"Preserved source field {field} changed: {row_id}")
    meaning = result.get("meaning_vi")
    if not isinstance(meaning, str) or not meaning.strip():
        raise ValueError(f"Empty meaning_vi: {row_id}")

    _append_journal(journal_path, {
        "source_row_id": row_id,
        "source_hash": result["translation_source_hash"],
        "result": result,
    })
    current = _index_rows(checkpoint["entries"], "checkpoint")
    previous = current.get(row_id)
    if previous and isinstance(previous.get("meaning_vi"), str) and previous["meaning_vi"].strip():
        return
    if previous is None:
        checkpoint["entries"].append(result)
    else:
        checkpoint["entries"] = [
            result if str(row.get("source_row_id")) == row_id else row
            for row in checkpoint["entries"]
        ]
    checkpoint["translated_record_count"] = len(checkpoint["entries"])
    _atomic_json(checkpoint_path, checkpoint)


def _replay_journal(
    checkpoint_path: Path,
    journal_path: Path,
    checkpoint: dict[str, Any],
    source_by_id: dict[str, dict[str, Any]],
) -> int:
    applied = 0
    current = _index_rows(checkpoint["entries"], "checkpoint")
    for record in _read_journal(journal_path):
        row_id = str(record["source_row_id"])
        source = source_by_id.get(row_id)
        result = record["result"]
        if source is None or record.get("source_hash") != _context_hash(source):
            continue
        previous = current.get(row_id)
        has_meaning = isinstance(previous.get("meaning_vi"), str) and bool(
            previous["meaning_vi"].strip()
        ) if previous else False
        if has_meaning:
            continue
        for field in PRESERVED_FIELDS:
            if result.get(field) != source.get(field):
                raise ValueError(f"Journal changed preserved field {field}: {row_id}")
        if result.get("translation_source_hash") != _context_hash(source):
            raise ValueError(f"Journal context hash mismatch: {row_id}")
        if previous is None:
            checkpoint["entries"].append(result)
        else:
            checkpoint["entries"] = [
                result if str(row.get("source_row_id")) == row_id else row
                for row in checkpoint["entries"]
            ]
        current[row_id] = result
        checkpoint["translated_record_count"] = len(checkpoint["entries"])
        _atomic_json(checkpoint_path, checkpoint)
        applied += 1
    return applied


def _select_pending(
    source_rows: list[dict[str, Any]],
    checkpoint_rows: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    if limit != 500:
        raise ValueError("M2 requires exactly 500 records")
    source = _index_rows(source_rows, "source")
    checkpoint = _index_rows(checkpoint_rows, "checkpoint")
    pending = []
    for row_id, row in source.items():
        previous = checkpoint.get(row_id, {})
        meaning = previous.get("meaning_vi")
        if isinstance(meaning, str) and meaning.strip():
            continue
        pending.append(row)
        if len(pending) == limit:
            break
    if len(pending) != limit:
        raise ValueError(f"Expected 500 pending records; found {len(pending)}")
    return pending


def submit_batch(
    source_path: Path,
    checkpoint_path: Path,
    manifest_path: Path,
    input_path: Path,
    *,
    client: Any | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Prepare and submit exactly 500 records; persist Batch ID before returning."""
    configured_model = model or os.getenv("AI_MODEL", "").strip()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not configured_model or not api_key:
        raise ValueError("AI_MODEL and OPENAI_API_KEY are required")
    if os.getenv("AI_BASE_URL", "").strip():
        raise ValueError("OpenAI Batch requires the official endpoint; AI_BASE_URL must be empty")
    if manifest_path.exists():
        raise FileExistsError(
            f"Manifest already exists; collect/resume it instead: {manifest_path}"
        )
    source_payload = _read_payload(source_path, "source")
    checkpoint = _read_payload(checkpoint_path, "checkpoint")
    if len(source_payload["entries"]) != 30_731:
        raise ValueError("Source corpus must contain exactly 30,731 records")
    if checkpoint.get("translated_record_count") != len(checkpoint["entries"]):
        raise ValueError("Checkpoint count metadata does not match entries")
    selected = _select_pending(source_payload["entries"], checkpoint["entries"], 500)
    by_custom = {_custom_id(str(row["source_row_id"])): row for row in selected}
    if len(by_custom) != 500:
        raise ValueError("Batch custom_id collision")
    input_path.parent.mkdir(parents=True, exist_ok=True)
    with input_path.open("w", encoding="utf-8") as stream:
        for row in selected:
            request = _request_line(row, configured_model)
            stream.write(json.dumps(request, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    api = client or OpenAI(api_key=api_key, max_retries=2, timeout=60)
    with input_path.open("rb") as stream:
        uploaded = api.files.create(file=stream, purpose="batch")
    batch = api.batches.create(
        input_file_id=uploaded.id,
        endpoint="/v1/chat/completions",
        completion_window="24h",
        metadata={"project": "mAnki", "milestone": "M2", "records": "500"},
    )
    manifest = {
        "schema_version": 1,
        "milestone": "M2",
        "model": configured_model,
        "requested_records": 500,
        "source_count": len(source_payload["entries"]),
        "checkpoint_count_at_submit": len(checkpoint["entries"]),
        "source_row_ids": [str(row["source_row_id"]) for row in selected],
        "custom_ids": list(by_custom),
        "input_file_id": uploaded.id,
        "batch_id": batch.id,
        "status": batch.status,
        "output_file_id": None,
        "error_file_id": None,
        "persisted_source_row_ids": [],
    }
    _atomic_json(manifest_path, manifest)
    return manifest


def collect_batch(
    source_path: Path,
    checkpoint_path: Path,
    manifest_path: Path,
    journal_path: Path,
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Collect a previously submitted Batch and persist each valid row immediately."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key and client is None:
        raise ValueError("OPENAI_API_KEY is required")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("milestone") != "M2" or len(manifest.get("source_row_ids", [])) != 500:
        raise ValueError("Manifest is not a valid M2 500-record manifest")
    source_payload = _read_payload(source_path, "source")
    checkpoint = _read_payload(checkpoint_path, "checkpoint")
    source_by_id = _index_rows(source_payload["entries"], "source")
    if len(source_by_id) != 30_731:
        raise ValueError("Source corpus must contain exactly 30,731 unique records")
    _replay_journal(checkpoint_path, journal_path, checkpoint, source_by_id)
    checkpoint = _read_payload(checkpoint_path, "checkpoint")
    checkpoint_by_id = _index_rows(checkpoint["entries"], "checkpoint")
    selected = {row_id: source_by_id[row_id] for row_id in manifest["source_row_ids"]}
    rows_by_custom = {_custom_id(row_id): row for row_id, row in selected.items()}
    api = client or OpenAI(api_key=api_key, max_retries=2, timeout=60)
    batch = api.batches.retrieve(manifest["batch_id"])
    manifest["status"] = batch.status
    if batch.status != "completed":
        _atomic_json(manifest_path, manifest)
        if batch.status in {"failed", "expired", "cancelled"}:
            raise RuntimeError(f"Batch ended with status {batch.status}")
        persisted_count = len(manifest["persisted_source_row_ids"])
        return {
            "status": batch.status,
            "batch_id": batch.id,
            "persisted": persisted_count,
            "pending": 500 - persisted_count,
        }
    manifest["output_file_id"] = batch.output_file_id
    manifest["error_file_id"] = batch.error_file_id
    _atomic_json(manifest_path, manifest)
    if not batch.output_file_id:
        raise RuntimeError("Completed Batch has no output_file_id")
    content = api.files.content(batch.output_file_id).content.decode("utf-8")
    seen: set[str] = set()
    persisted = set(manifest["persisted_source_row_ids"])
    errors: list[dict[str, str]] = []
    for raw_line in content.splitlines():
        if not raw_line.strip():
            continue
        line = json.loads(raw_line)
        custom_id = str(line.get("custom_id"))
        if custom_id not in rows_by_custom:
            raise ValueError(f"Unknown Batch custom_id: {custom_id}")
        if custom_id in seen:
            raise ValueError(f"Duplicate Batch custom_id: {custom_id}")
        seen.add(custom_id)
        row = rows_by_custom[custom_id]
        row_id = str(row["source_row_id"])
        try:
            result = _parse_output_line(line, rows_by_custom, manifest["model"])
            _persist_one(checkpoint_path, journal_path, checkpoint, source_by_id, result)
            checkpoint_by_id[row_id] = result
            persisted.add(row_id)
            manifest["persisted_source_row_ids"] = sorted(persisted)
            manifest["status"] = "collecting"
            _atomic_json(manifest_path, manifest)
        except (ValueError, TypeError, KeyError) as exc:
            errors.append({"source_row_id": row_id, "error": str(exc)})
    missing = sorted(set(manifest["source_row_ids"]) - seen)
    manifest["status"] = "collected" if not missing and not errors else "partial"
    manifest["missing_source_row_ids"] = missing
    manifest["row_errors"] = errors
    _atomic_json(manifest_path, manifest)
    return {
        "status": manifest["status"],
        "batch_id": batch.id,
        "requested": 500,
        "returned": len(seen),
        "persisted": len(persisted),
        "missing": len(missing),
        "row_errors": len(errors),
        "checkpoint_count": len(checkpoint["entries"]),
        "journal": str(journal_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    submit = sub.add_parser("submit")
    collect = sub.add_parser("collect")
    for command in (submit, collect):
        command.add_argument("--source", type=Path, required=True)
        command.add_argument("--checkpoint", type=Path, required=True)
        command.add_argument("--manifest", type=Path, required=True)
    submit.add_argument("--input-jsonl", type=Path, required=True)
    collect.add_argument("--journal", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "submit":
        result = submit_batch(args.source, args.checkpoint, args.manifest, args.input_jsonl)
    else:
        result = collect_batch(args.source, args.checkpoint, args.manifest, args.journal)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
