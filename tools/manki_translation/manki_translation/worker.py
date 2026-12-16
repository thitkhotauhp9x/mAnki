"""Deterministic, non-overlapping translation worker partitioning."""
from __future__ import annotations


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
