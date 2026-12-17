"""Validation and import logic for the mAnki corpus."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

VALID_STATUSES = {"translated_unreviewed", "needs_review"}
DEFAULT_PRIORITIES = {
    "49744958866": 20,
    "49985143777": 30,
    "49989699462": 10,
}
SOURCE_FIELDS = (
    "word", "topic", "category", "part_of_speech", "cefr_level",
    "word_list", "sublist_id", "word_list_url", "word_url",
)


class ImportValidationError(ValueError):
    """Raised when source or translation artifacts fail integrity checks."""


@dataclass(frozen=True)
class TranslationArtifact:
    run_id: str
    path: Path
    payload: dict[str, Any]
    sha256: str
    rows: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class ValidatedCorpus:
    source_payload: dict[str, Any]
    source_rows: dict[str, dict[str, Any]]
    source_sha256: str
    translations: tuple[TranslationArtifact, ...]
    conflict_ids: frozenset[str]
    canonical: dict[str, tuple[str, int]]


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def row_sha256(row: dict[str, Any]) -> str:
    return sha256_bytes(canonical_json(row))


def load_json(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ImportValidationError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
        raise ImportValidationError(f"{path} must be a JSON object with an entries array")
    return payload, sha256_bytes(raw)


def _index_rows(rows: list[Any], label: str) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ImportValidationError(f"{label}: row {index} is not an object")
        source_id = row.get("source_row_id")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ImportValidationError(f"{label}: row {index} has no source_row_id")
        if source_id in indexed:
            raise ImportValidationError(f"{label}: duplicate source_row_id {source_id}")
        indexed[source_id] = row
    return indexed


def validate_corpus(
    source_path: Path,
    translation_specs: Iterable[tuple[str, Path]],
    priorities: dict[str, int] | None = None,
    expected_rows: int = 30731,
) -> ValidatedCorpus:
    source_payload, source_hash = load_json(source_path)
    source_rows = _index_rows(source_payload["entries"], "source")
    if len(source_rows) != expected_rows:
        raise ImportValidationError(
            f"Expected {expected_rows} source rows, found {len(source_rows)}"
        )

    priority_map = dict(DEFAULT_PRIORITIES)
    if priorities:
        priority_map.update(priorities)

    artifacts: list[TranslationArtifact] = []
    seen_runs: set[str] = set()
    all_versions: dict[str, list[tuple[str, str, int]]] = {}

    for run_id, path in translation_specs:
        if not run_id.isdigit():
            raise ImportValidationError(f"Invalid workflow run ID: {run_id!r}")
        if run_id in seen_runs:
            raise ImportValidationError(f"Duplicate translation run ID: {run_id}")
        seen_runs.add(run_id)
        payload, artifact_hash = load_json(path)
        rows = _index_rows(payload["entries"], f"translation run {run_id}")
        if set(rows) != set(source_rows):
            missing = len(set(source_rows) - set(rows))
            extra = len(set(rows) - set(source_rows))
            raise ImportValidationError(
                f"Run {run_id} source ID set mismatch (missing={missing}, extra={extra})"
            )

        valid_rows: dict[str, dict[str, Any]] = {}
        for source_id, row in rows.items():
            source = source_rows[source_id]
            for field in SOURCE_FIELDS:
                if row.get(field) != source.get(field):
                    raise ImportValidationError(
                        f"Run {run_id}: source field mismatch for {source_id}: {field}"
                    )
            status = row.get("translation_status")
            meaning = row.get("meaning_vi")
            if status is None:
                continue
            if status not in VALID_STATUSES:
                raise ImportValidationError(
                    f"Run {run_id}: unsupported translation status {status!r} for {source_id}"
                )
            if not isinstance(meaning, str) or not meaning.strip():
                raise ImportValidationError(
                    f"Run {run_id}: translated row has empty meaning_vi: {source_id}"
                )
            source_hash_value = row.get("translation_source_hash")
            source_context = {
                key: (str(source.get(key)).strip() or None) if source.get(key) is not None else None
                for key in ("word", "part_of_speech", "topic", "category", "cefr_level")
            }
            expected_source_hash = sha256_bytes(json.dumps(
                source_context, ensure_ascii=False, sort_keys=True
            ).encode("utf-8"))
            if source_hash_value != expected_source_hash:
                raise ImportValidationError(
                    f"Run {run_id}: stale or invalid translation_source_hash for {source_id}"
                )
            valid_rows[source_id] = row
            all_versions.setdefault(source_id, []).append(
                (run_id, row_sha256({
                    key: row.get(key) for key in (
                        "meaning_vi", "translation_status", "translation_model",
                        "translation_reviewed", "translation_review_reason",
                        "translation_usage", "translation_source_hash",
                    )
                }), priority_map.get(run_id, 0))
            )

        artifacts.append(
            TranslationArtifact(run_id, path, payload, artifact_hash, valid_rows)
        )

    conflict_ids = frozenset(
        source_id
        for source_id, versions in all_versions.items()
        if len({version_hash for _, version_hash, _ in versions}) > 1
    )
    canonical: dict[str, tuple[str, int]] = {}
    for source_id, versions in all_versions.items():
        run_id, _, priority = max(versions, key=lambda item: (item[2], item[0]))
        canonical[source_id] = (run_id, priority)

    return ValidatedCorpus(
        source_payload, source_rows, source_hash, tuple(artifacts),
        conflict_ids, canonical
    )


def import_validated_corpus(
    connection: Any,
    corpus: ValidatedCorpus,
    batch_size: int = 500,
) -> dict[str, int]:
    """Import source rows and translation versions; commit each artifact atomically."""
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")

    totals = {
        "source_rows": 0,
        "translation_versions": 0,
        "conflicts": len(corpus.conflict_ids),
        "canonical_rows": len(corpus.canonical),
        "artifacts": 0,
    }

    cursor = connection.cursor()
    try:
        connection.start_transaction()
        source_values = [
            (
                source_id,
                row.get("word", ""),
                row.get("topic"),
                row.get("category"),
                row.get("part_of_speech"),
                row.get("cefr_level"),
                canonical_json(row).decode("utf-8"),
                row_sha256(row),
            )
            for source_id, row in corpus.source_rows.items()
        ]
        source_sql = """
            INSERT IGNORE INTO corpus_entries
            (source_row_id, word, topic, category, part_of_speech, cefr_level,
             source_payload, source_sha256)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        """
        for batch in _chunks(source_values, batch_size):
            cursor.executemany(source_sql, batch)
            totals["source_rows"] += len(batch)

        # Verify existing source rows have exactly the same content; never overwrite source data.
        for batch in _chunks(list(corpus.source_rows), batch_size):
            placeholders = ",".join(["%s"] * len(batch))
            cursor.execute(
                f"SELECT source_row_id, source_sha256 FROM corpus_entries "
                f"WHERE source_row_id IN ({placeholders})",
                tuple(batch),
            )
            existing = dict(cursor.fetchall())
            for source_id in batch:
                if existing.get(source_id) != row_sha256(corpus.source_rows[source_id]):
                    raise ImportValidationError(
                        f"Stored source row differs from immutable source: {source_id}"
                    )
        connection.commit()

        for artifact in corpus.translations:
            batch_key = sha256_bytes(
                f"{artifact.run_id}:{artifact.sha256}".encode("utf-8")
            )
            connection.start_transaction()
            cursor.execute(
                """
                INSERT IGNORE INTO translation_runs
                (source_run_id, artifact_name, artifact_sha256,
                 source_row_count, translated_row_count, metadata)
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                (
                    artifact.run_id,
                    artifact.path.name,
                    artifact.sha256,
                    len(corpus.source_rows),
                    len(artifact.rows),
                    json.dumps({
                        "source_sha256": corpus.source_sha256,
                        "conflict_count_in_input_set": len(corpus.conflict_ids),
                    }, ensure_ascii=False),
                ),
            )
            cursor.execute(
                """
                SELECT artifact_sha256 FROM translation_runs WHERE source_run_id=%s
                """,
                (artifact.run_id,),
            )
            existing_run = cursor.fetchone()
            if not existing_run or existing_run[0] != artifact.sha256:
                raise ImportValidationError(
                    f"Run ID {artifact.run_id} already exists with a different artifact hash"
                )

            cursor.execute(
                """
                INSERT IGNORE INTO corpus_import_batches
                (batch_key, source_run_id, artifact_name, artifact_sha256, status)
                VALUES (%s,%s,%s,%s,'running')
                """,
                (batch_key, artifact.run_id, artifact.path.name, artifact.sha256),
            )
            cursor.execute(
                "SELECT status FROM corpus_import_batches WHERE batch_key=%s",
                (batch_key,),
            )
            batch_status = cursor.fetchone()
            if batch_status and batch_status[0] == "completed":
                connection.commit()
                totals["artifacts"] += 1
                continue

            values = []
            for source_id, row in artifact.rows.items():
                translation_payload = {
                    key: row.get(key) for key in (
                        "meaning_vi", "translation_status", "translation_model",
                        "translation_reviewed", "translation_review_reason",
                        "translation_usage", "translation_source_hash",
                    )
                }
                values.append((
                    source_id,
                    artifact.run_id,
                    row["meaning_vi"],
                    row["translation_status"],
                    row.get("translation_model"),
                    int(bool(row.get("translation_reviewed", False))),
                    row.get("translation_review_reason"),
                    json.dumps(row.get("translation_usage"), ensure_ascii=False)
                    if row.get("translation_usage") is not None else None,
                    row["translation_source_hash"],
                    row_sha256(translation_payload),
                    int(source_id in corpus.conflict_ids),
                    canonical_json(row).decode("utf-8"),
                ))
            insert_sql = """
                INSERT IGNORE INTO translation_versions
                (source_row_id, source_run_id, meaning_vi, translation_status,
                 translation_model, translation_reviewed, translation_review_reason,
                 translation_usage, translation_source_hash, translation_sha256,
                 is_conflict, raw_translation_payload)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """
            for batch in _chunks(values, batch_size):
                cursor.executemany(insert_sql, batch)

            # Idempotency guard: an existing (source_row_id, run_id) must match exactly.
            for batch in _chunks(list(artifact.rows), batch_size):
                placeholders = ",".join(["%s"] * len(batch))
                cursor.execute(
                    f"SELECT source_row_id, translation_sha256 FROM translation_versions "
                    f"WHERE source_run_id=%s AND source_row_id IN ({placeholders})",
                    (artifact.run_id, *batch),
                )
                stored = dict(cursor.fetchall())
                for source_id in batch:
                    row = artifact.rows[source_id]
                    translation_payload = {
                        key: row.get(key) for key in (
                            "meaning_vi", "translation_status", "translation_model",
                            "translation_reviewed", "translation_review_reason",
                            "translation_usage", "translation_source_hash",
                        )
                    }
                    if stored.get(source_id) != row_sha256(translation_payload):
                        raise ImportValidationError(
                            f"Existing translation differs for {source_id} in run {artifact.run_id}"
                        )

            cursor.execute(
                """
                UPDATE translation_versions SET is_conflict=1
                WHERE source_row_id IN (
                    SELECT source_row_id FROM (
                        SELECT source_row_id FROM translation_versions
                        GROUP BY source_row_id HAVING COUNT(DISTINCT translation_sha256) > 1
                    ) AS conflict_rows
                )
                """
            )

            cursor.execute(
                """
                UPDATE corpus_import_batches
                SET source_rows_seen=%s, translations_seen=%s, conflicts_seen=%s,
                    status='completed', completed_at=CURRENT_TIMESTAMP, error_message=NULL
                WHERE batch_key=%s
                """,
                (
                    len(corpus.source_rows),
                    len(artifact.rows),
                    sum(1 for source_id in artifact.rows if source_id in corpus.conflict_ids),
                    batch_key,
                ),
            )
            connection.commit()
            totals["translation_versions"] += len(artifact.rows)
            totals["artifacts"] += 1

        # Canonical pointer is promoted only when incoming priority is higher.
        connection.start_transaction()
        for source_id, (run_id, priority) in corpus.canonical.items():
            cursor.execute(
                """
                SELECT translation_id FROM translation_versions
                WHERE source_row_id=%s AND source_run_id=%s
                """,
                (source_id, run_id),
            )
            selected = cursor.fetchone()
            if not selected:
                raise ImportValidationError(
                    f"Canonical version missing for {source_id} from run {run_id}"
                )
            cursor.execute(
                """
                INSERT INTO canonical_translations
                (source_row_id, translation_id, selection_reason, selection_priority)
                VALUES (%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE
                    translation_id=IF(VALUES(selection_priority)>selection_priority,
                                      VALUES(translation_id), translation_id),
                    selection_reason=IF(VALUES(selection_priority)>selection_priority,
                                        VALUES(selection_reason), selection_reason),
                    selection_priority=GREATEST(selection_priority, VALUES(selection_priority))
                """,
                (
                    source_id, selected[0],
                    f"workflow-run-priority:{priority}", priority,
                ),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()

    return totals


def _chunks(items: list[Any], size: int) -> Iterable[list[Any]]:
    for offset in range(0, len(items), size):
        yield items[offset:offset + size]
