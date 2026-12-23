"""알고리즘을 한 단계씩 실행하며 화면에 그릴 상태를 기록한다.

각 함수는 제너레이터이며, 단계마다 step()으로 만든 dict를 내보낸다.
- array: 그 순간의 배열 전체
- marks: {인덱스: 역할}. 역할은 compare(비교), swap(이동), pivot(기준), found(찾음)
- done: 위치가 확정된 인덱스 목록
- active: 지금 살펴보는 구간 [시작, 끝]. 없으면 None
- line: CODE에서 강조할 줄 번호(1부터)
- counts: 지금까지의 비교 횟수(compare)와 배열에 값을 쓴 횟수(write)
- message: 단계 설명
- ask: 도전 모드에서 낼 질문. 비교하는 단계에만 있다
"""
import re

from notes import NOTES, versus

# 숫자를 한국어로 읽을 때 받침이 있는 끝자리: 영/십, 일, 삼, 육, 칠, 팔
FINAL_CONSONANT = "013678"


def fix_josa(message):
    """'12을(를)'처럼 적은 조사를 숫자의 받침에 맞게 '12를'로 고친다."""
    def choose(match):
        digit, bracket, first, second = match.groups()
        with_final, without_final = (second, first) if first == "와" else (first, second)
        return digit + bracket + (with_final if digit in FINAL_CONSONANT else without_final)

    return re.sub(r"(\d)(\]?)(을|은|이|와|과)\((를|는|가|과|와)\)", choose, message)


def step(array, counts, line, message, marks=None, done=(), active=None, ask=None):
    return {
        "array": list(array),
        "marks": dict(marks or {}),
        "done": sorted(done),
        "active": list(active) if active else None,
        "line": line,
        "counts": dict(counts),
        "message": fix_josa(message),
        "ask": ask,
    }


def new_counts():
    """비교는 값끼리(탐색은 찾는 값과) 견준 횟수다. 자리 바꾸기 한 번은 쓰기 2번으로 센다."""
    return {"compare": 0, "write": 0}


def question(prompt, choices, answer, why):
    """다음에 할 행동을 묻는 질문. answer는 알고리즘이 실제로 할 행동의 위치다."""
    return {"prompt": fix_josa(prompt), "choices": choices, "answer": int(answer), "why": fix_josa(why)}


# ---------- 정렬 ----------

BUBBLE_CODE = """def bubble_sort(a):
    for end in range(len(a) - 1, 0, -1):
        swapped = False
        for i in range(end):
            if a[i] > a[i + 1]:
                a[i], a[i + 1] = a[i + 1], a[i]
                swapped = True
        if not swapped:
            break
    return a"""


def bubble_sort(numbers):
    a = list(numbers)
    c = new_counts()
    n = len(a)
    done = set()
    for end in range(n - 1, 0, -1):
        swapped = False
        for i in range(end):
            c["compare"] += 1
            yield step(a, c, 5, f"{a[i]}와(과) {a[i + 1]}을(를) 비교합니다.",
                       {i: "compare", i + 1: "compare"}, done,
                       ask=question("두 블록의 자리를 바꿀까요?", ["바꾼다", "그대로 둔다"], a[i] <= a[i + 1],
                                    f"왼쪽 {a[i]}이(가) 오른쪽 {a[i + 1]}보다 클 때만 바꿉니다."))
            if a[i] > a[i + 1]:
                a[i], a[i + 1] = a[i + 1], a[i]
                swapped = True
                c["write"] += 2
                yield step(a, c, 6, f"왼쪽이 더 크므로 {a[i]}와(과) {a[i + 1]}의 자리를 바꿨습니다.",
                           {i: "swap", i + 1: "swap"}, done)
        done.add(end)
        if not swapped:
            yield step(a, c, 9, "한 번도 바꾸지 않았으니 이미 정렬된 상태입니다.", done=range(n))
            break
    yield step(a, c, 10, "정렬이 끝났습니다.", done=range(n))


SELECTION_CODE = """def selection_sort(a):
    for start in range(len(a) - 1):
        smallest = start
        for i in range(start + 1, len(a)):
            if a[i] < a[smallest]:
                smallest = i
        a[start], a[smallest] = a[smallest], a[start]
    return a"""


def selection_sort(numbers):
    a = list(numbers)
    c = new_counts()
    n = len(a)
    for start in range(n - 1):
        done = range(start)
        smallest = start
        for i in range(start + 1, n):
            c["compare"] += 1
            yield step(a, c, 5, f"{a[i]}이(가) 현재 최솟값 {a[smallest]}보다 작은지 비교합니다.",
                       {smallest: "pivot", i: "compare"}, done,
                       ask=question(f"{a[i]}이(가) 새로운 최솟값일까요?", ["새 최솟값이다", "아니다"],
                                    a[i] >= a[smallest],
                                    f"지금까지의 최솟값 {a[smallest]}보다 작을 때만 바뀝니다."))
            if a[i] < a[smallest]:
                smallest = i
                yield step(a, c, 6, f"새로운 최솟값은 {a[i]}입니다.", {i: "pivot"}, done)
        a[start], a[smallest] = a[smallest], a[start]
        c["write"] += 2
        yield step(a, c, 7, f"최솟값 {a[start]}을(를) {start}번 자리에 놓았습니다.",
                   {start: "swap", smallest: "swap"}, done)
    yield step(a, c, 8, "정렬이 끝났습니다.", done=range(n))


INSERTION_CODE = """def insertion_sort(a):
    for i in range(1, len(a)):
        j = i
        while j > 0 and a[j - 1] > a[j]:
            a[j - 1], a[j] = a[j], a[j - 1]
            j -= 1
    return a"""


def insertion_sort(numbers):
    a = list(numbers)
    c = new_counts()
    n = len(a)
    for i in range(1, n):
        j = i
        yield step(a, c, 3, f"{a[i]}을(를) 왼쪽의 정렬된 구간에 끼워 넣습니다.",
                   {i: "pivot"}, active=(0, i))
        while j > 0:
            c["compare"] += 1
            yield step(a, c, 4, f"{a[j - 1]}이(가) {a[j]}보다 큰지 비교합니다.",
                       {j - 1: "compare", j: "pivot"}, active=(0, i),
                       ask=question(f"{a[j - 1]}을(를) 오른쪽으로 밀까요?", ["한 칸 민다", "여기서 멈춘다"],
                                    a[j - 1] <= a[j],
                                    f"왼쪽 {a[j - 1]}이(가) 끼워 넣을 {a[j]}보다 클 때만 밉니다."))
            if a[j - 1] <= a[j]:
                break
            a[j - 1], a[j] = a[j], a[j - 1]
            c["write"] += 2
            yield step(a, c, 5, f"{a[j]}이(가) 더 크므로 오른쪽으로 한 칸 밀었습니다.",
                       {j - 1: "pivot", j: "swap"}, active=(0, i))
            j -= 1
    yield step(a, c, 7, "정렬이 끝났습니다.", done=range(n))


MERGE_CODE = """def merge_sort(a, lo=0, hi=None):
    if hi is None:
        hi = len(a) - 1
    if lo >= hi:
        return a
    mid = (lo + hi) // 2
    merge_sort(a, lo, mid)
    merge_sort(a, mid + 1, hi)
    left, right = a[lo:mid + 1], a[mid + 1:hi + 1]
    for k in range(lo, hi + 1):
        if not right or (left and left[0] <= right[0]):
            a[k] = left.pop(0)
        else:
            a[k] = right.pop(0)
    return a"""


def merge_sort(numbers):
    a = list(numbers)
    c = new_counts()
    n = len(a)

    def sort(lo, hi):
        if lo >= hi:
            return
        mid = (lo + hi) // 2
        yield step(a, c, 6, f"{lo}~{hi}번 구간을 {lo}~{mid}번과 {mid + 1}~{hi}번으로 나눕니다.",
                   active=(lo, hi))
        yield from sort(lo, mid)
        yield from sort(mid + 1, hi)
        left, right = a[lo:mid + 1], a[mid + 1:hi + 1]
        yield step(a, c, 9, f"정렬된 두 묶음 {left}와(과) {right}을(를) 합칩니다.", active=(lo, hi))
        for k in range(lo, hi + 1):
            if left and right:
                c["compare"] += 1
                yield step(a, c, 11, f"남은 왼쪽 묶음은 {left}, 오른쪽 묶음은 {right}입니다. 맨 앞 값끼리 비교합니다.",
                           active=(lo, hi),
                           ask=question(f"{k}번 자리에 어느 값을 먼저 적을까요?",
                                        [f"왼쪽 묶음의 {left[0]}", f"오른쪽 묶음의 {right[0]}"],
                                        left[0] > right[0],
                                        "두 묶음의 맨 앞 값 중 작은 값을 먼저 적습니다. 같으면 왼쪽이 먼저입니다."))
            if not right or (left and left[0] <= right[0]):
                a[k] = left.pop(0)
                line, side = 12, "왼쪽"
            else:
                a[k] = right.pop(0)
                line, side = 14, "오른쪽"
            c["write"] += 1
            yield step(a, c, line, f"{side} 묶음의 {a[k]}을(를) {k}번 자리에 적었습니다.",
                       {k: "swap"}, active=(lo, hi))

    yield from sort(0, n - 1)
    yield step(a, c, 15, "정렬이 끝났습니다.", done=range(n))


QUICK_CODE = """def quick_sort(a, lo=0, hi=None):
    if hi is None:
        hi = len(a) - 1
    if lo >= hi:
        return a
    pivot = a[hi]
    p = lo
    for i in range(lo, hi):
        if a[i] < pivot:
            a[i], a[p] = a[p], a[i]
            p += 1
    a[p], a[hi] = a[hi], a[p]
    quick_sort(a, lo, p - 1)
    quick_sort(a, p + 1, hi)
    return a"""


def quick_sort(numbers):
    a = list(numbers)
    c = new_counts()
    n = len(a)
    done = set()

    def sort(lo, hi):
        if lo > hi:
            return
        if lo == hi:
            done.add(lo)
            return
        pivot = a[hi]
        yield step(a, c, 6, f"구간의 마지막 값 {pivot}을(를) 기준(피벗)으로 정합니다.",
                   {hi: "pivot"}, done, (lo, hi))
        p = lo
        for i in range(lo, hi):
            c["compare"] += 1
            yield step(a, c, 9, f"{a[i]}이(가) 기준 {pivot}보다 작은지 비교합니다.",
                       {hi: "pivot", i: "compare"}, done, (lo, hi),
                       ask=question(f"{a[i]}을(를) 왼쪽으로 보낼까요?", ["왼쪽으로 보낸다", "그대로 둔다"],
                                    a[i] >= pivot, f"기준 {pivot}보다 작은 값만 왼쪽으로 보냅니다."))
            if a[i] < pivot:
                a[i], a[p] = a[p], a[i]
                c["write"] += 2
                yield step(a, c, 10, f"기준보다 작은 {a[p]}을(를) 왼쪽 {p}번 자리로 보냈습니다.",
                           {hi: "pivot", i: "swap", p: "swap"}, done, (lo, hi))
                p += 1
        a[p], a[hi] = a[hi], a[p]
        done.add(p)
        c["write"] += 2
        yield step(a, c, 12, f"기준 {pivot}의 자리가 {p}번으로 확정됐습니다.",
                   {p: "swap"}, done, (lo, hi))
        yield from sort(lo, p - 1)
        yield from sort(p + 1, hi)

    yield from sort(0, n - 1)
    yield step(a, c, 15, "정렬이 끝났습니다.", done=range(n))


# ---------- 탐색 ----------

LINEAR_CODE = """def linear_search(a, target):
    for i in range(len(a)):
        if a[i] == target:
            return i
    return -1"""


def linear_search(numbers, target):
    a = list(numbers)
    c = new_counts()
    for i, value in enumerate(a):
        c["compare"] += 1
        yield step(a, c, 3, f"{i}번 값 {value}이(가) {target}인지 확인합니다.",
                   {i: "compare"}, active=(i, len(a) - 1),
                   ask=question("다음에는 무엇을 할까요?", ["찾았다", "다음 칸으로 간다"], value != target,
                                f"지금 값은 {value}, 찾는 값은 {target}입니다."))
        if value == target:
            yield step(a, c, 4, f"{target}을(를) {i}번 자리에서 찾았습니다.", {i: "found"})
            return
    yield step(a, c, 5, f"끝까지 확인했지만 {target}은(는) 없습니다.")


BINARY_CODE = """def binary_search(a, target):
    left, right = 0, len(a) - 1
    while left <= right:
        mid = (left + right) // 2
        if a[mid] == target:
            return mid
        if a[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1"""


def binary_search(numbers, target):
    a = sorted(numbers)  # 이진 탐색은 정렬된 배열에서만 동작한다
    c = new_counts()
    left, right = 0, len(a) - 1
    yield step(a, c, 2, "이진 탐색은 정렬된 배열이 필요해서, 먼저 오름차순으로 정렬해 두었습니다.",
               active=(left, right))
    while left <= right:
        mid = (left + right) // 2
        c["compare"] += 1
        yield step(a, c, 5, f"가운데 {mid}번 값 {a[mid]}을(를) {target}과(와) 비교합니다.",
                   {mid: "compare"}, active=(left, right),
                   ask=question("다음에는 어디를 볼까요?", ["왼쪽 절반", "오른쪽 절반", "찾았다"],
                                2 if a[mid] == target else a[mid] < target,
                                f"가운데 값은 {a[mid]}, 찾는 값은 {target}입니다. 작은 값은 왼쪽, 큰 값은 오른쪽에 있습니다."))
        if a[mid] == target:
            yield step(a, c, 6, f"{target}을(를) {mid}번 자리에서 찾았습니다.", {mid: "found"})
            return
        if a[mid] < target:
            message, line = f"{a[mid]}은(는) {target}보다 작으니 왼쪽 절반을 버립니다.", 8
            left = mid + 1
        else:
            message, line = f"{a[mid]}은(는) {target}보다 크니 오른쪽 절반을 버립니다.", 10
            right = mid - 1
        # 남은 구간이 없으면 빈 구간이므로 active를 표시하지 않는다
        yield step(a, c, line, message, active=(left, right) if left <= right else None)
    yield step(a, c, 11, f"남은 구간이 없습니다. {target}은(는) 배열에 없습니다.")


def _info(name, kind, func, code, summary, best, average, worst, space):
    return {"name": name, "kind": kind, "func": func, "code": code, "summary": summary,
            "complexity": {"best": best, "average": average, "worst": worst, "space": space}}


ALGORITHMS = {
    "bubble": _info("버블 정렬", "sort", bubble_sort, BUBBLE_CODE,
                    "이웃한 두 값을 비교해 큰 값을 뒤로 보내기를 반복합니다.",
                    "O(n)", "O(n²)", "O(n²)", "O(1)"),
    "selection": _info("선택 정렬", "sort", selection_sort, SELECTION_CODE,
                       "남은 값 중 가장 작은 값을 골라 앞에서부터 채웁니다.",
                       "O(n²)", "O(n²)", "O(n²)", "O(1)"),
    "insertion": _info("삽입 정렬", "sort", insertion_sort, INSERTION_CODE,
                       "값을 하나씩 꺼내 이미 정렬된 왼쪽 구간의 알맞은 자리에 끼웁니다.",
                       "O(n)", "O(n²)", "O(n²)", "O(1)"),
    "merge": _info("병합 정렬", "sort", merge_sort, MERGE_CODE,
                   "반으로 계속 나눈 뒤, 정렬된 묶음끼리 합칩니다.",
                   "O(n log n)", "O(n log n)", "O(n log n)", "O(n)"),
    "quick": _info("퀵 정렬", "sort", quick_sort, QUICK_CODE,
                   "기준값보다 작은 값과 큰 값으로 나누기를 반복합니다.",
                   "O(n log n)", "O(n log n)", "O(n²)", "O(log n)"),
    "linear": _info("선형 탐색", "search", linear_search, LINEAR_CODE,
                    "처음부터 끝까지 하나씩 확인합니다.",
                    "O(1)", "O(n)", "O(n)", "O(1)"),
    "binary": _info("이진 탐색", "search", binary_search, BINARY_CODE,
                    "정렬된 배열의 가운데를 확인하고 절반씩 버립니다.",
                    "O(1)", "O(log n)", "O(log n)", "O(1)"),
}
for _key, _note in NOTES.items():
    ALGORITHMS[_key].update(_note, versus=versus(_key))


def run(key, numbers, target=None):
    """알고리즘을 끝까지 실행해 단계 목록을 반환한다."""
    info = ALGORITHMS[key]
    if info["kind"] == "search":
        if target is None:
            raise ValueError("탐색 알고리즘에는 찾을 값이 필요합니다")
        return list(info["func"](numbers, target))
    return list(info["func"](numbers))
