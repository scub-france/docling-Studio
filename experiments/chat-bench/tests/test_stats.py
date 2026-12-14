"""The scoring functions of the bench, on numbers worked out by hand."""

from __future__ import annotations

import math

import pytest

from chatbench import stats


def test_wilson_matches_the_textbook_interval():
    found = stats.wilson(8, 10)
    assert found.value == pytest.approx(0.8)
    # Wilson 95 % for 8/10: 0.4902 .. 0.9433.
    assert found.low == pytest.approx(0.4902, abs=1e-4)
    assert found.high == pytest.approx(0.9433, abs=1e-4)


def test_wilson_stays_inside_zero_and_one():
    assert stats.wilson(0, 5).low == 0.0
    assert stats.wilson(5, 5).high == 1.0
    # 30 right of 30: the lower bound the preregistration quotes.
    assert stats.wilson(30, 30).low == pytest.approx(0.886, abs=1e-3)


def test_wilson_of_nothing_is_not_measured():
    assert stats.wilson(0, 0).value is None


def test_recall_at_k_counts_a_gold_ranked_within_k():
    ranks = [1, 2, 5, None]
    assert stats.recall_at_k(ranks, 1).value == pytest.approx(0.25)
    assert stats.recall_at_k(ranks, 4).value == pytest.approx(0.5)
    assert stats.recall_at_k(ranks, 5).value == pytest.approx(0.75)


def test_strict_and_any_recall_for_several_golds():
    assert stats.all_within([1, 3], 4)
    assert not stats.all_within([1, 6], 4)
    assert stats.any_within([1, 6], 4)
    assert not stats.any_within([None, 6], 4)
    assert not stats.all_within([], 4)


def test_rank_of_breaks_ties_in_reading_order():
    assert stats.rank_of([0.2, 0.9, 0.9, 0.1], 1) == 1
    assert stats.rank_of([0.2, 0.9, 0.9, 0.1], 2) == 2
    assert stats.rank_of([0.2, 0.9, 0.9, 0.1], 3) == 4


def test_attribution_precision_counts_citations_not_rows():
    counts = {"r1": (1, 1), "r2": (0, 3), "r3": (0, 0)}
    found = stats.precision_by_cluster(counts, seed=1, resamples=200)
    # 1 right citation of 4; the row that cited nothing is not a cluster.
    assert found.value == pytest.approx(0.25)
    assert found.n == 2
    assert found.low <= found.value <= found.high


def test_paired_precision_difference_is_second_minus_first():
    first = {"r1": (1, 2), "r2": (1, 2)}
    second = {"r1": (2, 2), "r2": (2, 2)}
    found = stats.paired_precision_diff(first, second, seed=1, resamples=200)
    assert found.value == pytest.approx(0.5)
    # Every resample has the same difference: the interval is a point.
    assert found.low == pytest.approx(0.5)
    assert found.high == pytest.approx(0.5)


def test_paired_diff_with_a_median_centre():
    first = {"a": 1.0, "b": 2.0, "c": 3.0}
    second = {"a": 2.0, "b": 2.5, "c": 13.0}
    found = stats.paired_diff(first, second, seed=1, resamples=200, centre=stats.median)
    assert found.value == pytest.approx(1.0)


def test_bootstrap_is_deterministic_for_a_seed():
    counts = {f"r{i}": (i % 3 == 0, 1) for i in range(30)}
    counts = {row: (int(right), cited) for row, (right, cited) in counts.items()}
    one = stats.precision_by_cluster(counts, seed=494, resamples=300)
    two = stats.precision_by_cluster(counts, seed=494, resamples=300)
    assert one == two


def test_auroc_of_a_perfect_and_a_useless_score():
    assert stats.auroc([0.9, 0.8, 0.1, 0.2], [True, True, False, False]) == 1.0
    assert stats.auroc([0.1, 0.2, 0.9, 0.8], [True, True, False, False]) == 0.0
    assert stats.auroc([0.5, 0.5, 0.5, 0.5], [True, False, True, False]) == 0.5


def test_auroc_counts_ties_half():
    # Positive 0.5 against negatives 0.5 (tie) and 0.1 (win): (0.5 + 1) / 2.
    assert stats.auroc([0.5, 0.5, 0.1], [True, False, False]) == pytest.approx(0.75)


def test_auroc_needs_both_classes():
    assert stats.auroc([0.3, 0.4], [True, True]) is None


def test_auroc_by_cluster_pools_rows():
    pairs = {"r1": [(1.0, True), (0.0, False)], "r2": [(0.2, True), (0.8, False)]}
    found = stats.auroc_by_cluster(pairs, seed=1, resamples=200)
    # Pooled: positives 1.0, 0.2; negatives 0.0, 0.8 → 3 wins of 4.
    assert found.value == pytest.approx(0.75)


def test_mcnemar_exact_on_discordant_pairs():
    first = {i: i < 5 for i in range(10)}
    second = {i: True for i in range(10)}
    found = stats.mcnemar_exact(first, second)
    assert (found["b"], found["c"]) == (5, 0)
    assert found["p"] == pytest.approx(2 / 2**5)
    assert stats.mcnemar_exact({1: True}, {1: True})["p"] == 1.0


def test_percentiles_interpolate():
    assert stats.median([3, 1, 2]) == 2
    assert stats.percentile([0, 10], 90) == pytest.approx(9)
    assert stats.percentile([], 50) is None


def test_rank_relative_matches_the_product_threshold():
    relative = stats.rank_relative([2.0, 4.0, 3.0])
    assert relative == [0.0, 1.0, 0.5]
    assert stats.rank_relative([1.0, 1.0]) == [0.0, 0.0]
    assert all(not math.isnan(value) for value in relative)
