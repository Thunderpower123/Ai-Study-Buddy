"""F28 calibration protocol: a fixed, data-independent split of the gold set into a calibration half and a report half."""
from collections import Counter

import pytest


def _items():
    # 3 categories, deliberately unsorted and with an odd count in one category
    ids = {"factual": ["q01", "q02", "q03", "q04", "q05"],
           "followup": ["q31", "q30", "q32", "q33"],
           "unanswerable": ["q36", "q35", "q34"]}
    return [{"id": i, "category": c} for c, group in ids.items() for i in group]


def test_split_is_a_partition_with_both_halves_in_every_category():
    from eval.score import split_half

    items = _items()
    halves = split_half(items)
    assert set(halves) == {i["id"] for i in items}
    assert set(halves.values()) == {"calibration", "report"}
    for category in {i["category"] for i in items}:
        counts = Counter(halves[i["id"]] for i in items if i["category"] == category)
        assert counts["calibration"] >= 1 and counts["report"] >= 1
        assert abs(counts["calibration"] - counts["report"]) <= 1


def test_split_does_not_depend_on_input_order():
    from eval.score import split_half

    items = _items()
    assert split_half(items) == split_half(list(reversed(items)))


def test_split_alternates_by_sorted_id_starting_with_calibration():
    from eval.score import split_half

    halves = split_half(_items())
    assert [halves[i] for i in ("q01", "q02", "q03", "q04", "q05")] == [
        "calibration", "report", "calibration", "report", "calibration"]
    assert [halves[i] for i in ("q30", "q31", "q32", "q33")] == [
        "calibration", "report", "calibration", "report"]


def test_split_rejects_duplicate_ids():
    from eval.score import split_half

    with pytest.raises(ValueError):
        split_half([{"id": "q01", "category": "a"}, {"id": "q01", "category": "a"}])
