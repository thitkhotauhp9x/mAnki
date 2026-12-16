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
