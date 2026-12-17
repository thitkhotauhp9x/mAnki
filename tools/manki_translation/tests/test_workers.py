import json

import pytest

from manki_translation.quality import PRESERVED_FIELDS
from manki_translation.worker import worker_bounds


def test_two_entry_workers_are_contiguous_and_non_overlapping():
    shards = [worker_bounds(10, index, 2) for index in range(5)]
    assert shards == [(0, 2), (2, 4), (4, 6), (6, 8), (8, 10)]
    flattened = [index for start, end in shards for index in range(start, end)]
    assert flattened == list(range(10))
    assert len(flattened) == len(set(flattened))


def test_last_worker_can_receive_partial_shard():
    assert worker_bounds(5, 2, 2) == (4, 5)


@pytest.mark.parametrize(
    ("total", "worker", "size"),
    [(-1, 0, 2), (4, -1, 2), (4, 0, 0), (4, 2, 2)],
)
def test_invalid_or_out_of_range_worker_is_rejected(total, worker, size):
    with pytest.raises(ValueError):
        worker_bounds(total, worker, size)


def test_worker_indices_never_overlap_for_full_corpus():
    total = 30731
    shards = [worker_bounds(total, index, 2) for index in range((total + 1) // 2)]
    covered = [position for start, end in shards for position in range(start, end)]
    assert covered == list(range(total))
    assert len(covered) == len(set(covered))


def test_cli_worker_index_selects_exact_two_entries():
    from manki_translation.cli import build_parser

    args = build_parser().parse_args([
        "translate", "--backend", "local", "--input-json", "source.json",
        "--worker-index", "3",
    ])
    assert args.worker_index == 3
    assert args.limit == 0



def _write_worker_file(path, source_rows, translated_ids):
    rows = []
    for row in source_rows:
        item = dict(row)
        if row["source_row_id"] in translated_ids:
            item.update({
                "meaning_vi": "nghĩa thử",
                "translation_provider": "local",
                "translation_status": "translated_unreviewed",
            })
        rows.append(item)
    path.write_text(json.dumps({"entries": rows}, ensure_ascii=False), encoding="utf-8")


def _complete_source_row(row_id):
    return {
        "source_row_id": row_id,
        "word": f"word-{row_id}",
        "topic": "Topic",
        "category": "Category",
        "word_list": "List",
        "sublist_id": "list-1",
        "word_list_url": "https://example.test/list",
        "word_url": f"https://example.test/{row_id}",
        "cefr_level": "B1",
        "part_of_speech": "noun",
        "part_of_speech_status": "provided",
    }


def test_merge_worker_outputs_combines_disjoint_shards(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row(str(i)) for i in range(5)]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    paths = [tmp_path / "worker0.json", tmp_path / "worker1.json"]
    _write_worker_file(paths[0], source_rows, {"0", "1"})
    _write_worker_file(paths[1], source_rows, {"2", "3"})
    output_path = tmp_path / "merged.json"

    report = merge_worker_outputs(source_path, paths, output_path)

    merged = json.loads(output_path.read_text(encoding="utf-8"))
    translated = [
        row for row in merged["entries"]
        if row.get("translation_provider") == "local"
    ]
    assert report["merged_translations"] == 4
    assert [row["source_row_id"] for row in translated] == ["0", "1", "2", "3"]
    assert merged["entries"][4] == source_rows[4]


def test_merge_worker_outputs_rejects_wrong_worker_shard(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row(str(i)) for i in range(4)]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    _write_worker_file(worker_path, source_rows, {"1", "2"})

    with pytest.raises(ValueError, match="shard mismatch"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")


def test_merge_worker_outputs_rejects_modified_source_metadata(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row(str(i)) for i in range(2)]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    altered = [dict(row) for row in source_rows]
    altered[0]["word"] = "tampered"
    altered[0].update({"translation_provider": "local", "meaning_vi": "x"})
    altered[1].update({"translation_provider": "local", "meaning_vi": "y"})
    worker_path.write_text(json.dumps({"entries": altered}), encoding="utf-8")

    with pytest.raises(ValueError, match="changed source field word"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")


@pytest.mark.parametrize("field", PRESERVED_FIELDS)
def test_merge_worker_outputs_rejects_changes_to_every_preserved_field(tmp_path, field):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row("0"), _complete_source_row("1")]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    _write_worker_file(worker_path, source_rows, {"0", "1"})

    altered = json.loads(worker_path.read_text(encoding="utf-8"))
    altered["entries"][0][field] = "tampered"
    worker_path.write_text(json.dumps(altered), encoding="utf-8")

    with pytest.raises(ValueError, match=f"changed source field {field}"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")


def test_merge_worker_outputs_rejects_metadata_changes_in_untranslated_rows(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row(str(i)) for i in range(4)]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    _write_worker_file(worker_path, source_rows, {"0", "1"})

    payload = json.loads(worker_path.read_text(encoding="utf-8"))
    payload["entries"][3]["category"] = "Tampered"
    worker_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="changed source field category"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")


def test_merge_worker_outputs_rejects_reordered_source_rows(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row(str(i)) for i in range(4)]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    _write_worker_file(worker_path, source_rows, {"0", "1"})

    payload = json.loads(worker_path.read_text(encoding="utf-8"))
    payload["entries"][0], payload["entries"][1] = (
        payload["entries"][1],
        payload["entries"][0],
    )
    worker_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="source entry order or identity mismatch"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")


def test_merge_worker_outputs_rejects_non_object_worker_entries(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row("0"), _complete_source_row("1")]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    worker_path.write_text(json.dumps({"entries": [None, None]}), encoding="utf-8")

    with pytest.raises(ValueError, match="entries must contain objects only"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")



@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("[]", "Source JSON must contain an object"),
        ('{"entries": null}', "entries array"),
        ('{"entries": [null]}', "objects only"),
        ('{"entries": [{}]}', "missing or duplicate"),
        ('{"entries": [{"source_row_id":"x"},{"source_row_id":"x"}]}',
         "missing or duplicate"),
    ],
)
def test_load_worker_source_rejects_invalid_source_payloads(tmp_path, payload, message):
    from manki_translation.worker import _load_worker_source

    path = tmp_path / "source.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        _load_worker_source(path)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("[]", "output must be an object"),
        ('{"entries": null}', "no entries array"),
        ('{"entries": [null]}', "objects only"),
    ],
)
def test_read_worker_shard_rejects_invalid_worker_payloads(
    tmp_path, payload, message
):
    from manki_translation.worker import _read_worker_shard

    source_rows = [_complete_source_row("0"), _complete_source_row("1")]
    path = tmp_path / "worker.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        _read_worker_shard(
            0, path, source_rows=source_rows,
            source_ids=["0", "1"], worker_size=2,
        )


def test_merge_worker_outputs_rejects_overlapping_worker_claims(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row(str(i)) for i in range(4)]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    first = tmp_path / "worker0.json"
    second = tmp_path / "worker1.json"
    _write_worker_file(first, source_rows, {"0", "1"})
    _write_worker_file(second, source_rows, {"0", "1"})
    with pytest.raises(ValueError, match="shard mismatch"):
        merge_worker_outputs(source_path, [first, second], tmp_path / "merged.json")


def test_merge_worker_outputs_requires_expected_number_of_translations(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row("0"), _complete_source_row("1")]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    empty_worker = tmp_path / "worker.json"
    _write_worker_file(empty_worker, source_rows, set())
    with pytest.raises(ValueError, match="Expected 2 translated records, got 0"):
        merge_worker_outputs(source_path, [empty_worker], tmp_path / "merged.json")


def test_merge_worker_outputs_with_no_workers_preserves_source(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [_complete_source_row("0")]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"metadata": "kept", "entries": source_rows}),
                           encoding="utf-8")
    output_path = tmp_path / "nested" / "merged.json"
    report = merge_worker_outputs(source_path, [], output_path)
    result = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["merged_translations"] == 0
    assert result["metadata"] == "kept"
    assert result["entries"] == source_rows
