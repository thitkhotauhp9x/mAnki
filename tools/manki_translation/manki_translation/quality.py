"""Read-only quality checks for source and translated Oxford vocabulary data."""
from __future__ import annotations
import hashlib
from collections import Counter, defaultdict
from typing import Any, cast

VALID_CEFR = {"A1", "A2", "B1", "B2", "C1", "C2"}
VALID_STATUS = {"translated_unreviewed", "needs_review", "translation_failed"}
SOURCE_FIELDS = (
    "word", "topic", "category", "word_list", "sublist_id",
    "word_list_url", "word_url", "cefr_level",
)
PRESERVED_FIELDS = SOURCE_FIELDS + ("part_of_speech", "part_of_speech_status")


def _get_entries(payload: dict[str, Any], label: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
        raise ValueError(f"{label} must contain an entries array")
    if any(not isinstance(row, dict) for row in payload["entries"]):
        raise ValueError(f"{label}.entries must contain objects only")
    return cast(list[dict[str, Any]], payload["entries"])


def _index(rows: list[dict[str, Any]]) -> tuple[dict[str, dict], list[str]]:
    indexed: dict[str, dict] = {}
    errors: list[str] = []
    for i, row in enumerate(rows):
        value = row.get("source_row_id")
        if value is None or not str(value).strip():
            errors.append(f"missing-at-index:{i}")
            continue
        key = str(value)
        if key in indexed:
            errors.append(f"duplicate:{key}")
        else:
            indexed[key] = row
    return indexed, errors


def _rank(seed: str, row_id: str) -> str:
    return hashlib.sha256(f"{seed}:{row_id}".encode()).hexdigest()


def _review_strata(entries: list[dict[str, Any]], seed: str
                   ) -> dict[tuple[str, str], list[dict[str, Any]]]:
    strata: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in entries:
        if row.get("translation_status") == "translated_unreviewed":
            strata[(str(row.get("topic") or ""), str(row.get("category") or ""))].append(row)
    for rows in strata.values():
        rows.sort(key=lambda row: _rank(seed, str(row.get("source_row_id", ""))))
    return strata


def _round_robin_review_rows(
    strata: dict[tuple[str, str], list[dict[str, Any]]],
    selected: dict[str, dict[str, Any]],
    remaining: int,
) -> None:
    keys = sorted(strata)
    cursor = 0
    while remaining and keys:
        progressed = False
        for key in keys:
            if cursor < len(strata[key]):
                row = strata[key][cursor]
                row_id = str(row.get("source_row_id", ""))
                if row_id and row_id not in selected:
                    selected[row_id] = row
                    remaining -= 1
                    progressed = True
                    if not remaining:
                        break
        if not progressed:
            break
        cursor += 1


def build_review_sample(
    entries: list[dict[str, Any]],
    sample_size: int = 100,
    seed: str = "manki-m3-6",
) -> list[dict[str, Any]]:
    """Prioritize needs_review, then round-robin translated rows across Topic/Category."""
    if sample_size < 0:
        raise ValueError("sample_size must be >= 0")
    priority = [
        row for row in entries if row.get("translation_status") == "needs_review"
    ][:sample_size]
    selected = {
        str(row["source_row_id"]): row
        for row in priority if row.get("source_row_id") is not None
    }
    _round_robin_review_rows(
        _review_strata(entries, seed), selected, max(0, sample_size - len(selected))
    )
    fields = (
        "source_row_id", "word", "meaning_vi", "part_of_speech", "topic",
        "category", "cefr_level", "translation_status",
        "translation_review_reason", "translation_reviewed",
    )
    result = [{field: row.get(field) for field in fields} for row in selected.values()]
    return sorted(
        result,
        key=lambda row: (
            row["translation_status"] != "needs_review",
            str(row["topic"] or ""),
            str(row["category"] or ""),
            str(row["source_row_id"] or ""),
        ),
    )


def _audit_source(source_payload: dict[str, Any], source_rows: list[dict[str, Any]],
                  source_by_id: dict[str, dict], source_id_errors: list[str]
                  ) -> dict[str, Any]:
    errors = ["source_identity_errors"] if source_id_errors else []
    warnings: list[str] = []
    if (
        source_payload.get("entry_count") is not None
        and source_payload["entry_count"] != len(source_rows)
    ):
        errors.append("source_entry_count_mismatch")
    missing: Counter[str] = Counter()
    missing_pos = []
    invalid_cefr = []
    for row in source_rows:
        for field in SOURCE_FIELDS:
            if row.get(field) is None or not str(row.get(field)).strip():
                missing[field] += 1
        if row.get("cefr_level") not in VALID_CEFR:
            invalid_cefr.append(str(row.get("source_row_id")))
        if row.get("part_of_speech") is None or not str(row.get("part_of_speech")).strip():
            missing_pos.append({
                key: row.get(key)
                for key in ("source_row_id", "word", "topic", "category")
            })
    if missing:
        errors.append("source_required_fields_missing")
    if invalid_cefr:
        errors.append("source_invalid_cefr")
    if missing_pos:
        warnings.append("source_part_of_speech_missing")
    report = {
        "source_entries": len(source_rows),
        "source_unique_ids": len(source_by_id),
        "source_identity_error_count": len(source_id_errors),
        "source_missing_required_fields": dict(missing),
        "source_invalid_cefr_count": len(invalid_cefr),
        "source_missing_pos_count": len(missing_pos),
        "source_missing_pos_rows": missing_pos,
        "topic_count": len({row.get("topic") for row in source_rows}),
        "category_count": len({row.get("category") for row in source_rows}),
        "errors": errors, "warnings": warnings,
        "data_completion": not errors, "translation_completion": False,
        "semantic_completion": False, "translated_entries": 0,
        "translation_status_counts": {}, "review_sample": [],
    }
    return report


def _inspect_translation_row(
    row_id: str, row: dict[str, Any], original: dict[str, Any], issues: dict[str, Any]
) -> None:
    for field in PRESERVED_FIELDS:
        if row.get(field) != original.get(field):
            issues["changed_fields"].append({"source_row_id": row_id, "field": field})
    status = row.get("translation_status")
    issues["status_counts"][str(status) if status is not None else "<missing>"] += 1
    if status is None:
        issues["pending_count"] += 1
        return
    if status not in VALID_STATUS:
        issues["invalid_status"].append(row_id)
        return
    if status == "translation_failed":
        issues["failed_count"] += 1
    if status in {"translated_unreviewed", "needs_review"}:
        _inspect_translated_meaning(row_id, row, issues)
    _inspect_translation_usage(row_id, row, issues)


def _inspect_translated_meaning(
    row_id: str, row: dict[str, Any], issues: dict[str, Any]
) -> None:
    meaning = row.get("meaning_vi")
    if not isinstance(meaning, str) or not meaning.strip():
        issues["missing_meaning"].append(row_id)
    if not row.get("translation_source_hash"):
        issues["missing_hash"].append(row_id)
    if row.get("translation_reviewed") is True:
        issues["reviewed_count"] += 1
    if row.get("translation_reviewed") is not False and row.get("translation_reviewed") is not True and row.get("translation_reviewed") is not None:
        issues["invalid_status"].append(row_id)


def _inspect_translation_usage(
    row_id: str, row: dict[str, Any], issues: dict[str, Any]
) -> None:
    usage = row.get("translation_usage")
    if usage is not None and (
        not isinstance(usage, dict) or any(
            not isinstance(usage.get(key, 0), int) or usage.get(key, 0) < 0
            for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens")
        )
    ):
        issues["invalid_usage"].append(row_id)


def _new_translation_issues() -> dict[str, Any]:
    return {
        "changed_fields": [],
        "invalid_status": [],
        "missing_meaning": [],
        "missing_hash": [],
        "invalid_usage": [],
        "status_counts": Counter(),
        "reviewed_count": 0,
        "pending_count": 0,
        "failed_count": 0,
    }


def _record_translation_issues(
    row_id: str, row: dict, original: dict, issues: dict[str, Any]
) -> None:
    for field in PRESERVED_FIELDS:
        if row.get(field) != original.get(field):
            issues["changed_fields"].append({"source_row_id": row_id, "field": field})
    status = row.get("translation_status")
    issues["status_counts"][str(status) if status is not None else "<missing>"] += 1
    if status is None:
        issues["pending_count"] += 1
        return
    if status not in VALID_STATUS:
        issues["invalid_status"].append(row_id)
        return
    if status == "translation_failed":
        issues["failed_count"] += 1
    if status in {"translated_unreviewed", "needs_review"}:
        if not isinstance(row.get("meaning_vi"), str) or not row["meaning_vi"].strip():
            issues["missing_meaning"].append(row_id)
        if not row.get("translation_source_hash"):
            issues["missing_hash"].append(row_id)
        if row.get("translation_reviewed") is True:
            issues["reviewed_count"] += 1
        if row.get("translation_reviewed") is not False and row.get("translation_reviewed") is not True and row.get("translation_reviewed") is not None:
            issues["invalid_status"].append(row_id)
    usage = row.get("translation_usage")
    if usage is not None and (
        not isinstance(usage, dict) or any(
            not isinstance(usage.get(key, 0), int) or usage.get(key, 0) < 0
            for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens")
        )
    ):
        issues["invalid_usage"].append(row_id)


def _inspect_translations(
    source_by_id: dict[str, dict],
    translated_by_id: dict[str, dict],
) -> dict[str, Any]:
    issues = _new_translation_issues()
    for row_id, row in translated_by_id.items():
        original = source_by_id.get(row_id)
        if original is not None:
            _record_translation_issues(row_id, row, original, issues)
    return issues


def _translation_analysis(
    source_by_id: dict[str, dict],
    source_id_errors: list[str],
    translated_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    translated_by_id, translated_id_errors = _index(translated_rows)
    missing_ids = sorted(set(source_by_id) - set(translated_by_id))
    extra_ids = sorted(set(translated_by_id) - set(source_by_id))
    issues = _inspect_translations(source_by_id, translated_by_id)
    issue_names = (
        ("changed_fields", "translated_source_fields_changed"),
        ("invalid_status", "invalid_translation_status_or_review_flag"),
        ("missing_meaning", "translated_rows_missing_meaning"),
        ("missing_hash", "translated_rows_missing_source_hash"),
        ("invalid_usage", "invalid_translation_usage"),
    )
    complete = not (
        missing_ids or extra_ids or issues["pending_count"] or issues["failed_count"]
        or source_id_errors or translated_id_errors
        or any(issues[key] for key, _ in issue_names)
    )
    return {
        "translated_by_id": translated_by_id,
        "translated_id_errors": translated_id_errors,
        "missing_ids": missing_ids,
        "extra_ids": extra_ids,
        "issues": issues,
        "issue_names": issue_names,
        "complete": complete,
    }


def _append_translation_messages(
    analysis: dict[str, Any], errors: list[str], warnings: list[str]
) -> None:
    if analysis["translated_id_errors"]:
        errors.append("translated_identity_errors")
    if analysis["extra_ids"]:
        errors.append("translated_unknown_source_ids")
    for key, name in analysis["issue_names"]:
        if analysis["issues"][key]:
            errors.append(name)
    if analysis["missing_ids"]:
        warnings.append("source_rows_not_yet_translated")


def _semantic_completion(
    complete: bool, errors: list[str], translated_rows: list[dict[str, Any]]
) -> bool:
    reviewed = all(
        row.get("translation_reviewed") is True for row in translated_rows
        if row.get("translation_status") in {"translated_unreviewed", "needs_review"}
    )
    needs_review = any(
        row.get("translation_status") == "needs_review" for row in translated_rows
    )
    return complete and not errors and reviewed and not needs_review


def _update_translation_report(
    report: dict[str, Any],
    translated_rows: list[dict[str, Any]],
    analysis: dict[str, Any],
    review_sample_size: int,
    seed: str,
) -> dict[str, Any]:
    errors = report["errors"]
    warnings = report["warnings"]
    _append_translation_messages(analysis, errors, warnings)
    issues = analysis["issues"]
    translated_by_id = analysis["translated_by_id"]
    report.update({
        "translated_entries": len(translated_rows),
        "translated_unique_ids": len(translated_by_id),
        "translated_missing_source_ids_count": len(analysis["missing_ids"]),
        "translated_extra_ids_count": len(analysis["extra_ids"]),
        "translated_source_field_mismatch_count": len(issues["changed_fields"]),
        "translated_source_field_mismatches": issues["changed_fields"][:100],
        "invalid_translation_status_count": len(issues["invalid_status"]),
        "translated_missing_meaning_count": len(issues["missing_meaning"]),
        "translated_missing_source_hash_count": len(issues["missing_hash"]),
        "invalid_translation_usage_count": len(issues["invalid_usage"]),
        "translation_status_counts": dict(issues["status_counts"]),
        "translation_reviewed_count": issues["reviewed_count"],
        "translation_pending_count": issues["pending_count"],
        "translation_failed_count": issues["failed_count"],
        "translation_completion": analysis["complete"],
        "review_sample": build_review_sample(translated_rows, review_sample_size, seed),
        "errors": errors,
        "warnings": warnings,
        "data_completion": not errors,
        "semantic_completion": _semantic_completion(
            analysis["complete"], errors, translated_rows
        ),
    })
    return report


def audit_vocabulary(
    source_payload: dict[str, Any],
    translated_payload: dict[str, Any] | None = None,
    review_sample_size: int = 100,
    seed: str = "manki-m3-6",
) -> dict[str, Any]:
    """Audit integrity and metadata; never mutates either input."""
    source_rows = _get_entries(source_payload, "source")
    source_by_id, source_id_errors = _index(source_rows)
    report = _audit_source(source_payload, source_rows, source_by_id, source_id_errors)
    if translated_payload is None:
        return report
    translated_rows = _get_entries(translated_payload, "translated")
    analysis = _translation_analysis(source_by_id, source_id_errors, translated_rows)
    return _update_translation_report(
        report, translated_rows, analysis, review_sample_size, seed
    )
