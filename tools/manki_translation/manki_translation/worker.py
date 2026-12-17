"""Deterministic, non-overlapping translation worker partitioning."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .quality import PRESERVED_FIELDS


def worker_bounds(total_entries: int, worker_index: int, worker_size: int = 2) -> tuple[int, int]:
    """Return [start, end) for a zero-based worker; reject invalid/empty shards."""
    if total_entries < 0:
        raise ValueError("total_entries must be >= 0")
    if worker_index < 0:
        raise ValueError("worker_index must be >= 0")
    if worker_size < 1:
        raise ValueError("worker_size must be >= 1")
    start = worker_index * worker_size
    end = min(start + worker_size, total_entries)
    if start >= total_entries:
        raise ValueError(f"worker_index {worker_index} is outside {total_entries} entries")
    return start, end


def _load_worker_source(path: Path) -> tuple[dict, list[dict], list[str]]:
    source = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(source, dict):
        raise ValueError("Source JSON must contain an object")
    rows = source.get("entries")
    if not isinstance(rows, list):
        raise ValueError("Source JSON must contain an entries array")
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Source entries must contain objects only")
    ids = [
        str(row["source_row_id"]) if row.get("source_row_id") is not None else ""
        for row in rows
    ]
    if any(not row_id.strip() for row_id in ids) or len(ids) != len(set(ids)):
        raise ValueError("Source contains missing or duplicate source_row_id")
    return source, rows, ids


def _validate_worker_row(worker_index: int, row_id: str, row: dict, original: dict) -> None:
    for field in PRESERVED_FIELDS:
        if row.get(field) != original.get(field):
            raise ValueError(f"Worker {worker_index} changed source field {field} for {row_id}")


@dataclass
class _WorkerMergeState:
    source_rows: list[dict]
    source_ids: list[str]
    merged: dict[str, dict]
    claimed: set[str]
    worker_size: int


def _validate_worker_output_rows(
    worker_index: int,
    rows: list[dict],
    source_rows: list[dict],
    source_ids: list[str],
    *,
    start: int,
    end: int,
) -> tuple[list[dict], list[str]]:
    worker_ids = [
        str(row["source_row_id"]) if row.get("source_row_id") is not None else ""
        for row in rows
    ]
    if worker_ids != source_ids:
        raise ValueError(
            f"Worker {worker_index} source entry order or identity mismatch"
        )
    for row, original in zip(rows, source_rows, strict=True):
        row_id = str(original["source_row_id"])
        _validate_worker_row(worker_index, row_id, row, original)

    local_rows = [row for row in rows if row.get("translation_provider") == "local"]
    actual = [
        str(row["source_row_id"]) if row.get("source_row_id") is not None else ""
        for row in local_rows
    ]
    expected_ids = source_ids[start:end]
    if actual != expected_ids:
        raise ValueError(
            f"Worker {worker_index} shard mismatch: expected {expected_ids}, got {actual}"
        )
    return local_rows, actual


def _read_worker_shard(
    worker_index: int,
    path: str | Path,
    *,
    source_rows: list[dict],
    source_ids: list[str],
    worker_size: int,
) -> tuple[list[dict], list[str]]:
    start, end = worker_bounds(len(source_rows), worker_index, worker_size)
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Worker {worker_index} output must be an object")
    rows = payload.get("entries")
    if not isinstance(rows, list):
        raise ValueError(f"Worker {worker_index} output has no entries array")
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"Worker {worker_index} entries must contain objects only")
    return _validate_worker_output_rows(
        worker_index, rows, source_rows, source_ids, start=start, end=end
    )


def _merge_worker_rows(
    worker_index: int,
    local_rows: list[dict],
    actual: list[str],
    *,
    merged: dict[str, dict],
    claimed: set[str],
) -> None:
    overlap = claimed.intersection(actual)
    if overlap:
        raise ValueError(f"Duplicate worker translations: {sorted(overlap)}")
    for row in local_rows:
        row_id = str(row["source_row_id"])
        _validate_worker_row(worker_index, row_id, row, merged[row_id])
        merged[row_id] = {**merged[row_id], **row}
    claimed.update(actual)


def _apply_worker(
    worker_index: int, path: str | Path, state: _WorkerMergeState
) -> None:
    local_rows, actual = _read_worker_shard(
        worker_index,
        path,
        source_rows=state.source_rows,
        source_ids=state.source_ids,
        worker_size=state.worker_size,
    )
    _merge_worker_rows(
        worker_index,
        local_rows,
        actual,
        merged=state.merged,
        claimed=state.claimed,
    )


def _write_merged_output(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def merge_worker_outputs(
    source_path: str | Path,
    worker_paths: Sequence[str | Path],
    output_path: str | Path,
    *,
    worker_size: int = 2,
) -> dict[str, Any]:
    """Merge worker outputs; reject missing, duplicate, or out-of-shard translations."""
    source, source_rows, source_ids = _load_worker_source(Path(source_path))
    state = _WorkerMergeState(
        source_rows=source_rows,
        source_ids=source_ids,
        merged={str(row["source_row_id"]): dict(row) for row in source_rows},
        claimed=set(),
        worker_size=worker_size,
    )
    for worker_index, worker_path in enumerate(worker_paths):
        _apply_worker(worker_index, worker_path, state)
    expected_count = min(len(source_rows), len(worker_paths) * worker_size)
    if len(state.claimed) != expected_count:
        raise ValueError(
            f"Expected {expected_count} translated records, got {len(state.claimed)}"
        )
    result = {
        **source,
        "entries": [state.merged[row_id] for row_id in source_ids],
    }
    _write_merged_output(Path(output_path), result)
    return {
        "source_entries": len(source_rows),
        "merged_translations": len(state.claimed),
        "output": str(output_path),
    }
