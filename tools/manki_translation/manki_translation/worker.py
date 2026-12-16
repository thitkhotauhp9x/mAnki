"""Deterministic, non-overlapping translation worker partitioning."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence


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


def merge_worker_outputs(
    source_path: str | Path,
    worker_paths: Sequence[str | Path],
    output_path: str | Path,
    *,
    worker_size: int = 2,
) -> dict[str, Any]:
    """Merge worker outputs; reject missing, duplicate, or out-of-shard translations."""
    source_path = Path(source_path)
    output_path = Path(output_path)
    source = json.loads(source_path.read_text(encoding="utf-8"))
    source_rows = source.get("entries")
    if not isinstance(source_rows, list):
        raise ValueError("Source JSON must contain an entries array")
    source_ids = [str(row.get("source_row_id", "")) for row in source_rows]
    if not all(source_ids) or len(source_ids) != len(set(source_ids)):
        raise ValueError("Source contains missing or duplicate source_row_id")

    merged = {str(row["source_row_id"]): dict(row) for row in source_rows}
    claimed: set[str] = set()
    for worker_index, worker_path in enumerate(worker_paths):
        start, end = worker_bounds(len(source_rows), worker_index, worker_size)
        expected = set(source_ids[start:end])
        worker = json.loads(Path(worker_path).read_text(encoding="utf-8"))
        rows = worker.get("entries")
        if not isinstance(rows, list):
            raise ValueError(f"Worker {worker_index} output has no entries array")
        local_rows = [row for row in rows if row.get("translation_provider") == "local"]
        actual = [str(row.get("source_row_id", "")) for row in local_rows]
        if set(actual) != expected or len(actual) != len(expected):
            raise ValueError(
                f"Worker {worker_index} shard mismatch: "
                f"expected {sorted(expected)}, got {actual}"
            )
        overlap = claimed.intersection(actual)
        if overlap:
            raise ValueError(f"Duplicate worker translations: {sorted(overlap)}")
        for row in local_rows:
            row_id = str(row["source_row_id"])
            original = merged[row_id]
            for field in ("word", "part_of_speech", "topic", "category", "cefr_level"):
                if row.get(field) != original.get(field):
                    raise ValueError(
                        f"Worker {worker_index} changed source field {field} "
                        f"for {row_id}"
                    )
            merged[row_id] = {**original, **row}
        claimed.update(actual)

    expected_count = min(len(source_rows), len(worker_paths) * worker_size)
    if len(claimed) != expected_count:
        raise ValueError(f"Expected {expected_count} translated records, got {len(claimed)}")
    result = {**source, "entries": [merged[row_id] for row_id in source_ids]}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.name + ".tmp")
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    temporary.write_text(serialized, encoding="utf-8")
    temporary.replace(output_path)
    return {
        "source_entries": len(source_rows),
        "merged_translations": len(claimed),
        "output": str(output_path),
    }
