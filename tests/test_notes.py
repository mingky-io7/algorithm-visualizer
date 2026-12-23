"""비교 설명에 쓴 말이 실제 실행 결과와 맞는지 확인한다."""
import random
from functools import total_ordering
from itertools import combinations, permutations

import pytest

from algorithms import ALGORITHMS, run
from notes import NOTES

SORTS = [k for k, v in ALGORITHMS.items() if v["kind"] == "sort"]
SEARCHES = [k for k, v in ALGORITHMS.items() if v["kind"] == "search"]
UP, DOWN = list(range(1, 17)), list(range(16, 0, -1))
MIXED = [random.Random(i).sample(range(1, 100), 16) for i in range(30)]
SHORT = [list(p) for n in (2, 3, 4, 5, 6) for p in permutations(range(1, n + 1))]


def count(key, numbers, metric="compare", target=None):
    return run(key, numbers, target)[-1]["counts"][metric]


def mean(key, metric="compare"):
    return sum(count(key, a, metric) for a in MIXED) / len(MIXED)


def test_every_pair_has_both_sides():
    assert set(NOTES) == set(ALGORITHMS)
    for group in (SORTS, SEARCHES):
        for a, b in combinations(group, 2):
            text = ALGORITHMS[a]["versus"][b]
            assert text == ALGORITHMS[b]["versus"][a]
            assert ALGORITHMS[a]["name"] in text and ALGORITHMS[b]["name"] in text
        for key in group:
            assert set(ALGORITHMS[key]["versus"]) == set(group) - {key}


@total_ordering
class Card:
    """값은 같아도 이름표가 다른 카드."""

    def __init__(self, value, tag):
        self.value, self.tag = value, tag

    def __eq__(self, other):
        return self.value == other.value

    def __lt__(self, other):
        return self.value < other.value


@pytest.mark.parametrize("key", SORTS)
def test_stability(key):
    scope = {}
    exec(ALGORITHMS[key]["code"], scope)
    rng, kept = random.Random(1), True
    for _ in range(100):
        cards = [Card(rng.randint(1, 3), i) for i in range(7)]
        result = list(cards)
        result = scope[f"{key}_sort"](result) or result
        assert [c.value for c in result] == sorted(c.value for c in cards)
        kept = kept and all(a.tag < b.tag for a, b in zip(result, result[1:]) if a == b)
    assert kept is ALGORITHMS[key]["stable"]


def test_sorted_array_claims():
    assert count("bubble", UP) == count("insertion", UP) == 15  # 한 번만 훑는다
    assert count("quick", UP) == count("selection", UP) == 120  # 최악
    assert count("bubble", UP) < count("merge", UP)


def test_reversed_array_claims():
    assert count("insertion", DOWN) == 120
    assert count("selection", DOWN, "write") < count("bubble", DOWN, "write") / 5


def test_selection_never_changes():
    assert {(count("selection", a), count("selection", a, "write")) for a in [UP, DOWN, *MIXED]} == {(120, 30)}


def test_bubble_and_insertion():
    for a in SHORT + MIXED:
        assert count("bubble", a, "write") == count("insertion", a, "write")
        assert count("insertion", a) <= count("bubble", a)


def test_long_mixed_array_claims():
    for fast in ("merge", "quick"):
        for slow in ("bubble", "selection", "insertion"):
            assert mean(fast) < mean(slow)
    for other in ("bubble", "insertion", "merge", "quick"):
        assert mean("selection", "write") < mean(other, "write")


def test_merge_is_steady():
    counts = [count("merge", a) for a in [UP, DOWN, *MIXED]]
    assert max(counts) < 50 < count("quick", UP)


def test_search_claims():
    assert count("linear", UP, target=1) < count("binary", UP, target=1)
    assert count("linear", UP, target=99) == 16 and count("linear", UP[:8], target=99) == 8
    worst = [max(count("binary", UP[:n], target=t) for t in range(1, 18)) for n in (4, 8, 16)]
    assert worst == [3, 4, 5]
