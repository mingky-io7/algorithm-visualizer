import random

import pytest

from algorithms import ALGORITHMS, fix_josa, run

SORTS = [k for k, v in ALGORITHMS.items() if v["kind"] == "sort"]
SEARCHES = [k for k, v in ALGORITHMS.items() if v["kind"] == "search"]
CASES = [[2, 1], [1, 2, 3, 4], [5, 4, 3, 2, 1], [3, 3, 3], [2, 9, 2, 7, 9, 1],
         random.Random(7).choices(range(1, 100), k=16)]


def execute_shown_code(key, *args):
    """화면에 보여 주는 코드를 실제로 실행한다."""
    scope = {}
    exec(ALGORITHMS[key]["code"], scope)
    return scope[f"{key}_{ALGORITHMS[key]['kind']}"](*args)


@pytest.mark.parametrize("key", SORTS)
@pytest.mark.parametrize("numbers", CASES)
def test_sort_result(key, numbers):
    last = run(key, numbers)[-1]
    assert last["array"] == sorted(numbers)
    assert last["done"] == list(range(len(numbers)))


@pytest.mark.parametrize("key", SORTS)
def test_sort_keeps_original(key):
    numbers = [3, 1, 2]
    run(key, numbers)
    assert numbers == [3, 1, 2]


@pytest.mark.parametrize("key", SORTS)
@pytest.mark.parametrize("numbers", CASES)
def test_done_positions_never_change(key, numbers):
    """확정됐다고 표시한 자리는 실제로 최종 값이어야 한다."""
    for s in run(key, numbers):
        for i in s["done"]:
            assert s["array"][i] == sorted(numbers)[i]


@pytest.mark.parametrize("key", SEARCHES)
@pytest.mark.parametrize("target", [1, 5, 9])
def test_search_found(key, target):
    last = run(key, [9, 1, 5, 3], target)[-1]
    (index, role), = last["marks"].items()
    assert role == "found"
    assert last["array"][index] == target


@pytest.mark.parametrize("key", SEARCHES)
@pytest.mark.parametrize("target", [2, 99])
def test_search_not_found(key, target):
    steps = run(key, [9, 1, 5, 3], target)
    assert all("found" not in s["marks"].values() for s in steps)


@pytest.mark.parametrize("key", SEARCHES)
def test_search_needs_target(key):
    with pytest.raises(ValueError):
        run(key, [1, 2])


def test_binary_search_is_faster_than_linear():
    numbers = list(range(1, 17))

    def compares(key):
        return sum("compare" in s["marks"].values() for s in run(key, numbers, 16))

    assert compares("linear") == 16
    assert compares("binary") == 5


@pytest.mark.parametrize("key", SORTS)
@pytest.mark.parametrize("numbers", CASES)
def test_shown_sort_code_works(key, numbers):
    assert execute_shown_code(key, list(numbers)) == sorted(numbers)


@pytest.mark.parametrize("key", SEARCHES)
@pytest.mark.parametrize("target, expected", [(1, 0), (9, 3), (4, -1)])
def test_shown_search_code_works(key, target, expected):
    assert execute_shown_code(key, [1, 3, 5, 9], target) == expected


@pytest.mark.parametrize("key", ALGORITHMS)
def test_steps_point_at_real_places(key):
    numbers = [4, 2, 8, 6]
    code_lines = ALGORITHMS[key]["code"].splitlines()
    for s in run(key, numbers, 8):
        assert code_lines[s["line"] - 1].strip()
        assert all(0 <= i < len(numbers) for i in s["marks"])
        if s["active"]:
            assert 0 <= s["active"][0] <= s["active"][1] < len(numbers)


@pytest.mark.parametrize("raw, expected", [
    ("12을(를)", "12를"), ("10을(를)", "10을"), ("5은(는)", "5는"), ("7이(가)", "7이"),
    ("4와(과)", "4와"), ("8와(과)", "8과"), ("4과(와)", "4와"), ("8과(와)", "8과"),
    ("[1, 3]와(과)", "[1, 3]과"),
])
def test_fix_josa(raw, expected):
    assert fix_josa(raw) == expected


@pytest.mark.parametrize("key", ALGORITHMS)
def test_messages_have_no_raw_josa(key):
    for s in run(key, [4, 2, 8, 6], 5):
        assert "(" not in s["message"].replace("기준(피벗)", "")


@pytest.mark.parametrize("key, numbers, target, compare, write", [
    ("bubble", [1, 2, 3, 4], None, 3, 0),  # 한 바퀴만 돌고 끝난다
    ("bubble", [3, 2, 1], None, 3, 6),  # 세 번 비교, 세 번 교환
    ("selection", [3, 2, 1], None, 3, 4),  # 비교 2+1, 교환 2번
    ("insertion", [1, 2, 3, 4], None, 3, 0),
    ("insertion", [3, 2, 1], None, 3, 6),
    ("merge", [1, 2, 3, 4], None, 4, 8),  # 1+1+2번 비교, 4칸씩 두 층
    ("quick", [1, 2, 3], None, 3, 10),  # 비교 2+1, 제자리 교환까지 5번
    ("linear", [4, 5, 6], 6, 3, 0),
    ("binary", [1, 2, 3], 2, 1, 0),
])
def test_counts_match_hand_calculation(key, numbers, target, compare, write):
    assert run(key, numbers, target)[-1]["counts"] == {"compare": compare, "write": write}


@pytest.mark.parametrize("key", ALGORITHMS)
def test_counts_never_decrease(key):
    steps = run(key, CASES[-1], 5)
    assert steps[0]["counts"]["write"] == 0
    for before, after in zip(steps, steps[1:]):
        assert after["counts"]["compare"] >= before["counts"]["compare"]
        assert after["counts"]["write"] >= before["counts"]["write"]


# 질문에 답한 뒤 실제로 실행되는 코드 줄과 그에 맞는 정답 위치. 나머지 줄이면 other
NEXT_LINE = {
    "bubble": ({6: 0}, 1),
    "selection": ({6: 0}, 1),
    "insertion": ({5: 0}, 1),
    "merge": ({12: 0, 14: 1}, None),
    "quick": ({10: 0}, 1),
    "linear": ({4: 0}, 1),
    "binary": ({10: 0, 8: 1, 6: 2}, None),
}


@pytest.mark.parametrize("key", ALGORITHMS)
def test_challenge_answers_match_what_happens_next(key):
    rng = random.Random(1)
    lines, other = NEXT_LINE[key]
    seen = set()
    for _ in range(60):
        numbers = rng.choices(range(1, 12), k=rng.randint(2, 16))  # 같은 값이 자주 나온다
        steps = run(key, numbers, rng.randint(1, 12))
        assert steps[-1]["ask"] is None
        for now, after in zip(steps, steps[1:]):
            if now["ask"]:
                assert now["ask"]["answer"] == lines.get(after["line"], other)
                assert len(set(now["ask"]["choices"])) == len(now["ask"]["choices"])
                assert "(" not in now["ask"]["prompt"] + now["ask"]["why"]
                seen.add(now["ask"]["answer"])
    assert seen == set(range(len(choices_of(key))))


def choices_of(key):
    return next(s["ask"]["choices"] for s in run(key, [3, 1, 2], 2) if s["ask"])


@pytest.mark.parametrize("key", ALGORITHMS)
def test_every_comparison_has_a_question(key):
    steps = run(key, CASES[-1], 5)
    assert sum(1 for s in steps if s["ask"]) == steps[-1]["counts"]["compare"]
