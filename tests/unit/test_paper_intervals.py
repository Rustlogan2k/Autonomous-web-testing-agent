"""scripts/paper_intervals.py: the average-difference interval and the equivalence bound."""

from __future__ import annotations

import importlib.util
import random
import statistics
import sys
from pathlib import Path

import pytest

pytest.importorskip("scipy")

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str, path: Path):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


intervals = _load("paper_intervals", SCRIPTS / "paper_intervals.py")
compare = sys.modules["compare_with_webrled"]

A = [50.1, 52.3, 49.8, 51.0, 53.2]
B = [48.0, 47.5, 49.9, 46.2, 48.8, 47.1]


def test_one_group_matches_the_per_application_welch_interval() -> None:
    diff, lo, hi = intervals.welch_interval([(A, B)], 0.95)
    expected_diff, half, _ = compare.welch(A, B)
    assert diff == pytest.approx(expected_diff)
    assert (lo, hi) == pytest.approx((expected_diff - half, expected_diff + half))


def test_average_of_identical_groups_has_the_same_centre_and_a_narrower_interval() -> None:
    _, lo1, hi1 = intervals.welch_interval([(A, B)], 0.95)
    diff, lo6, hi6 = intervals.welch_interval([(A, B)] * 6, 0.95)
    assert diff == pytest.approx(statistics.mean(A) - statistics.mean(B))
    assert hi6 - lo6 < hi1 - lo1


def test_zero_variance_groups_give_a_point_interval() -> None:
    assert intervals.welch_interval([([85.0] * 5, [85.0] * 5)], 0.95) == (0.0, 0.0, 0.0)


def test_ninety_percent_interval_is_inside_the_ninety_five() -> None:
    _, lo95, hi95 = intervals.welch_interval([(A, B), (B, A), (A, A)], 0.95)
    _, lo90, hi90 = intervals.welch_interval([(A, B), (B, A), (A, A)], 0.90)
    assert lo95 < lo90 < hi90 < hi95


def test_bootstrap_interval_brackets_the_difference_and_is_reproducible() -> None:
    groups = [(A, B), (B, A), (A, B)]
    first = intervals.bootstrap_interval(groups, 2000, random.Random(0))
    again = intervals.bootstrap_interval(groups, 2000, random.Random(0))
    diff, _, _ = intervals.welch_interval(groups, 0.95)
    assert first == again
    assert first[0] < diff < first[1]
