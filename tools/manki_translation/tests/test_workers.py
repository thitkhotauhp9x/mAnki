import json

import pytest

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


def test_merge_worker_outputs_combines_disjoint_shards(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [
        {"source_row_id": str(i), "word": f"word{i}", "part_of_speech": "noun"}
        for i in range(5)
    ]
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

    source_rows = [
        {"source_row_id": str(i), "word": f"word{i}"}
        for i in range(4)
    ]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    _write_worker_file(worker_path, source_rows, {"1", "2"})

    with pytest.raises(ValueError, match="shard mismatch"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")


def test_merge_worker_outputs_rejects_modified_source_metadata(tmp_path):
    from manki_translation.worker import merge_worker_outputs

    source_rows = [
        {"source_row_id": str(i), "word": f"word{i}"}
        for i in range(2)
    ]
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps({"entries": source_rows}), encoding="utf-8")
    worker_path = tmp_path / "worker0.json"
    altered = [dict(row) for row in source_rows]
    altered[0]["word"] = "tampered"
    altered[0].update({"translation_provider": "local", "meaning_vi": "x"})
    altered[1].update({"translation_provider": "local", "meaning_vi": "y"})
    worker_path.write_text(json.dumps({"entries": altered}), encoding="utf-8")

    with pytest.raises(ValueError, match="changed source field"):
        merge_worker_outputs(source_path, [worker_path], tmp_path / "merged.json")
