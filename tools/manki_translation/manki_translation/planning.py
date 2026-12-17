"""Build a global, deterministic translation budget across corpus shards."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .translator import _context_hash, _should_skip_translation


def build_translation_plan(
    source_path: Path,
    resume_dir: Path,
    *,
    max_words: int = 0,
    shard_size: int = 2000,
    shard_count: int = 16,
) -> dict[str, Any]:
    """Select up to max_words untranslated rows globally, then group IDs by shard.

    A zero max_words value means no limit. Existing translations are excluded
    only when their source-context hash still matches the immutable source.
    """
    if max_words < 0:
        raise ValueError("max_words must be >= 0")
    if shard_size < 1 or shard_count < 1:
        raise ValueError("shard_size and shard_count must be >= 1")

    source = json.loads(source_path.read_text(encoding="utf-8"))
    if not isinstance(source, dict) or not isinstance(source.get("entries"), list):
        raise ValueError("Source JSON must contain an entries array")
    rows = source["entries"]
    if len(rows) > shard_size * shard_count:
        raise ValueError("Source corpus exceeds configured shard capacity")

    source_ids: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Source entries must be JSON objects")
        row_id = str(row.get("source_row_id", "")).strip()
        if not row_id:
            raise ValueError("Source row is missing source_row_id")
        source_ids.append(row_id)
    if len(source_ids) != len(set(source_ids)):
        raise ValueError("Source contains duplicate source_row_id")
    source_id_set = set(source_ids)

    previous_by_id: dict[str, dict[str, Any]] = {}
    for shard_index in range(shard_count):
        checkpoint_path = resume_dir / f"shard-{shard_index}.json"
        if not checkpoint_path.is_file():
            continue
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        checkpoint_rows = checkpoint.get("entries") if isinstance(checkpoint, dict) else None
        if not isinstance(checkpoint_rows, list):
            raise ValueError(f"Invalid checkpoint artifact: {checkpoint_path}")
        for previous in checkpoint_rows:
            if not isinstance(previous, dict):
                raise ValueError(f"Invalid row in checkpoint artifact: {checkpoint_path}")
            row_id = str(previous.get("source_row_id", "")).strip()
            if not row_id or row_id not in source_id_set:
                raise ValueError(f"Unknown or missing checkpoint source_row_id: {row_id!r}")
            if row_id in previous_by_id:
                raise ValueError(f"Duplicate checkpoint source_row_id: {row_id}")
            previous_by_id[row_id] = previous

    selected_by_shard: dict[int, list[str]] = {
        index: [] for index in range(shard_count)
    }
    selected_total = 0
    eligible_total = 0
    for source_index, row in enumerate(rows):
        previous = previous_by_id.get(source_ids[source_index], row)
        if _should_skip_translation(previous, _context_hash(row), retry_failed=False):
            continue
        eligible_total += 1
        if max_words and selected_total >= max_words:
            continue
        shard_index = source_index // shard_size
        selected_by_shard[shard_index].append(source_ids[source_index])
        selected_total += 1

    return {
        "source_entries": len(rows),
        "max_words": max_words,
        "eligible_untranslated": eligible_total,
        "selected_words": selected_total,
        "shards": {str(key): value for key, value in selected_by_shard.items()},
    }


def main() -> None:
    """Write one source-row-ID plan file per shard."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--resume-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-words", type=int, default=0)
    args = parser.parse_args()

    plan = build_translation_plan(
        args.source, args.resume_dir, max_words=args.max_words
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for shard, row_ids in plan["shards"].items():
        target = args.output_dir / f"shard-{shard}.json"
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(
            json.dumps(row_ids, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(target)
    summary = args.output_dir / "plan-summary.json"
    summary.write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        key: value for key, value in plan.items() if key != "shards"
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
