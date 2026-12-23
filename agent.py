"""알고리즘 실험 Agent.

목표를 받아 계획을 세우고(plan), 사람이 승인하면 도구를 골라 쓰며 실험한다(run).
완료 여부는 AI의 말이 아니라 verify_array()와 verify_winner()가 알고리즘을 직접 다시 실행해 정한다.

실험은 두 종류다.
- find: 조건을 모두 만족하는 배열 찾기
- rank: 여러 배열의 평균으로 1등 알고리즘 가리기
"""
import random
import threading
import uuid
from collections import OrderedDict
from typing import Annotated, Literal

from google.genai import types
from pydantic import BaseModel, Field, ValidationError, model_validator

import tutor
from algorithms import ALGORITHMS, run as run_steps

MAX_TURNS = 10  # AI를 부르는 최대 횟수
MAX_TOOL_CALLS = 20
SAMPLES = 200  # 순위를 검증할 때 새로 만드는 배열 수
TIE = 3  # 1등과 평균 차이가 이 퍼센트 이내면 공동 1등으로 본다

Key = Literal[tuple(ALGORITHMS)]
Kind = Literal["sort", "search"]
Metric = Literal["compare", "write"]
Value = Annotated[int, Field(ge=1, le=99)]
Numbers = Annotated[list[Value], Field(min_length=2, max_length=16)]
Length = Annotated[int, Field(ge=2, le=16)]
METRICS = {"compare": "비교 횟수", "write": "쓰기 횟수"}
KINDS = {"sort": "정렬", "search": "탐색"}

SHAPES = {
    "unsorted": ("정렬되지 않은", lambda a: a != sorted(a)),
    "sorted": ("이미 정렬된", lambda a: a == sorted(a)),
    "reversed": ("역순인", lambda a: a == sorted(a, reverse=True)),
    "distinct": ("같은 값이 없는", lambda a: len(set(a)) == len(a)),
    "duplicates": ("같은 값이 있는", lambda a: len(set(a)) < len(a)),
}
CONFLICTS = [{"unsorted", "sorted"}, {"sorted", "reversed"}, {"distinct", "duplicates"}]

PATTERNS = {
    "random": "무작위",
    "sorted": "정렬된",
    "reversed": "역순",
    "nearly_sorted": "거의 정렬된",
    "small_last": "정렬됐지만 가장 작은 값이 맨 뒤인",
    "few_values": "같은 값이 많은",
    "same": "모두 같은 값인",
}
Pattern = Literal[tuple(PATTERNS)]


def same_kind(key):
    return [k for k, info in ALGORITHMS.items() if info["kind"] == ALGORITHMS[key]["kind"]]


# ---------- 계획과 완료 조건 ----------

class Condition(BaseModel):
    algorithm: Key
    metric: Metric
    relation: Literal["fewer_than_rival", "more_than_rival", "at_most", "at_least"]
    rival: Literal[("none", "all", *ALGORITHMS)] = Field(
        description="견줄 알고리즘. all이면 같은 종류의 다른 알고리즘 모두. at_most와 at_least이면 none")
    amount: int = Field(ge=0, le=500, description="rival과의 최소 차이(1 이상), 또는 at_most/at_least의 기준 횟수")

    @model_validator(mode="after")
    def check(self):
        if ALGORITHMS[self.algorithm]["kind"] == "search" and self.metric == "write":
            raise ValueError("탐색은 쓰기를 하지 않습니다")
        if not self.relation.endswith("rival"):
            self.rival = "none"
            return self
        if self.rival != "all" and (self.rival == self.algorithm or self.rival not in same_kind(self.algorithm)):
            raise ValueError("같은 종류의 다른 알고리즘과 견주어야 합니다")
        if self.amount < 1:
            raise ValueError("차이는 1 이상이어야 합니다")
        return self

    @property
    def rivals(self):
        if self.rival == "all":
            return [k for k in same_kind(self.algorithm) if k != self.algorithm]
        return [] if self.rival == "none" else [self.rival]

    @property
    def text(self):
        info = ALGORITHMS[self.algorithm]
        start = f"{info['name']}의 {METRICS[self.metric]}가"
        if self.rival == "none":
            return f"{start} {self.amount}번 {'이하' if self.relation == 'at_most' else '이상'}이다"
        rival = f"다른 모든 {KINDS[info['kind']]}" if self.rival == "all" else ALGORITHMS[self.rival]["name"]
        return f"{start} {rival}보다 {self.amount}번 이상 {'적다' if self.relation == 'fewer_than_rival' else '많다'}"


class Plan(BaseModel):
    possible: bool = Field(description="횟수로 확인할 수 있는 목표이면 true")
    reason: str = Field(description="possible이 false인 이유. 가능하면 목표를 한 문장으로 다시 쓴 것")
    experiment: Literal["find", "rank"] = Field(description="find: 조건에 맞는 배열 하나 찾기. rank: 여러 배열의 평균으로 1등 알고리즘 가리기")
    min_length: Length
    max_length: Length
    conditions: list[Condition] = Field(max_length=3, description="find에서 모두 만족해야 하는 조건 1~3개. rank이면 빈 목록")
    shapes: list[Literal[tuple(SHAPES)]] = Field(max_length=2, description="find에서 배열 모양의 조건. 학생이 말하지 않았으면 빈 목록")
    rank_kind: Kind = Field(description="rank에서 겨룰 알고리즘 종류")
    rank_metric: Metric = Field(description="rank에서 잴 것")
    rank_by: Literal["fewest", "most"] = Field(description="rank에서 1등의 뜻. 가장 적은 쪽 또는 가장 많은 쪽")
    rank_pattern: Pattern = Field(description="rank에서 쓸 배열 모양")
    steps: list[str] = Field(min_length=1, max_length=5, description="실험 순서. 한국어 짧은 문장")

    @model_validator(mode="after")
    def check(self):
        if not self.possible:
            return self
        if self.min_length > self.max_length:
            raise ValueError("배열 길이 범위가 거꾸로입니다")
        if self.experiment == "rank":
            if self.rank_kind == "search" and self.rank_metric == "write":
                raise ValueError("탐색은 쓰기를 하지 않습니다")
            return self
        if not self.conditions:
            raise ValueError("조건이 없습니다")
        if len({ALGORITHMS[c.algorithm]["kind"] for c in self.conditions}) > 1:
            raise ValueError("정렬 조건과 탐색 조건을 섞을 수 없습니다")
        if any(pair <= set(self.shapes) for pair in CONFLICTS):
            raise ValueError("함께 만족할 수 없는 모양입니다")
        return self

    @property
    def condition(self):
        """사람이 승인하고 서버가 검사하는 완료 조건. AI의 글이 아니라 값에서 만든다."""
        length = (f"숫자 {self.min_length}개" if self.min_length == self.max_length
                  else f"숫자 {self.min_length}~{self.max_length}개")
        if self.experiment == "rank":
            most = "적은" if self.rank_by == "fewest" else "많은"
            return (f"{PATTERNS[self.rank_pattern]} 배열({length})에서 평균 {METRICS[self.rank_metric]}가 가장 {most} "
                    f"{KINDS[self.rank_kind]} 알고리즘을 맞힌다. 새 배열 {SAMPLES}개로 다시 재서 확인하고, "
                    f"1등과 {TIE}% 이내면 공동 1등으로 본다")
        shapes = "".join(f"{SHAPES[s][0]} " for s in self.shapes)
        return f"{shapes}{length} 배열에서 " + ", 그리고 ".join(c.text for c in self.conditions)


PLAN_SYSTEM = """당신은 알고리즘 실험을 설계하는 Agent입니다. 학생의 목표를 횟수로 확인할 수 있는 실험 계획으로 바꿉니다.

실험 종류(experiment)
- find: 조건에 맞는 배열 하나를 찾습니다. "~하는 배열", "~하는 경우", "~가 틀린 예(반례)"가 여기에 속합니다.
- rank: 배열 하나가 아니라 여러 배열의 평균으로 1등 알고리즘을 가립니다. "평균적으로", "보통", "대체로 어느 것이 제일"이 여기에 속합니다. rank_로 시작하는 값에 내용을 적고 conditions와 shapes는 비웁니다.

공통
- 측정할 수 있는 것은 비교 횟수(compare)와 쓰기 횟수(write)뿐입니다. "빠르다, 느리다"는 비교 횟수로 봅니다. 탐색은 비교 횟수만 잽니다.
- 배열은 1~99 정수 2~16개입니다. 학생이 개수를 말하지 않으면 6~10개로 합니다.
- 정렬끼리, 탐색끼리만 견줍니다. 이진 탐색을 실행할 때는 배열을 자동으로 정렬하므로 선형 탐색과 견줄 수 있습니다.

find의 조건(conditions)
- 학생이 말한 조건마다 하나씩, 최대 3개를 적습니다. 말하지 않은 조건을 더하지 않습니다.
- "모든 정렬 중 가장 적게"처럼 전체와 견주면 rival은 all입니다. 차이를 말하지 않으면 amount는 1입니다.
- "A는 항상 B보다 적게 비교한다"의 반례는 A가 B보다 비교를 많이 하는 배열입니다(more_than_rival).
- "가장 느린 배열"처럼 최대나 최소를 찾는 목표는 이론으로 알 수 있는 횟수를 기준으로 at_least나 at_most를 씁니다. 예: 퀵 정렬의 최대 비교 횟수는 n(n-1)/2이므로 8개면 28.
- 배열 모양을 말했으면 shapes에 적습니다. unsorted 정렬 안 됨, sorted 정렬됨, reversed 역순, distinct 같은 값 없음, duplicates 같은 값 있음.

가능 여부(possible)
- 목표가 이루어질지는 실험으로 확인할 일이니 미리 판단하지 않습니다. 이상하거나 어려워 보여도 횟수로 확인할 수 있으면 possible은 true입니다. 배열의 상태에 따라 단순한 알고리즘이 더 적게 비교할 수도 있습니다.
- possible이 false인 경우는 알고리즘 횟수와 관계없는 목표뿐입니다(날씨, 코드 작성 부탁 등). 이유를 쉬운 한국어로 씁니다.

steps에는 어떤 배열을 왜 시험할지 적습니다. 답을 미리 적지 않습니다."""


def make_plan(goal, feedback=None, previous=None, client=None):
    lines = [f"학생의 목표: {goal}", "쓸 수 있는 알고리즘:"]
    lines += [f"- {key}: {info['name']} ({info['kind']})" for key, info in ALGORITHMS.items()]
    if previous and feedback:
        lines += [f"이전 계획의 완료 조건: {previous.condition}", f"이전 계획의 순서: {previous.steps}",
                  f"학생이 요청한 수정: {feedback}"]
    return tutor.generate_json("\n".join(lines), PLAN_SYSTEM, Plan, "실험 계획을 만들지 못했습니다. 목표를 더 구체적으로 적어 주세요.", client)


class PlanStore:
    """승인을 기다리는 계획. 승인하면 꺼내 쓰므로 한 번 승인으로 한 번만 실행된다."""

    def __init__(self, size=200):
        self.plans = OrderedDict()
        self.size = size
        self.lock = threading.Lock()

    def add(self, goal, plan):
        with self.lock:
            plan_id = uuid.uuid4().hex
            self.plans[plan_id] = (goal, plan)
            while len(self.plans) > self.size:
                self.plans.popitem(last=False)
            return plan_id

    def take(self, plan_id):
        with self.lock:
            return self.plans.pop(plan_id, None)


# ---------- 재기와 검증 ----------

def measure(algorithm, numbers, target):
    return run_steps(algorithm, numbers, target)[-1]["counts"]


def average(total, count):
    """소수 첫째 자리까지의 평균. JavaScript와 결과가 같도록 정수로만 반올림한다."""
    return (total * 20 + count) // (2 * count) / 10


def judge(plan, numbers, target=None):
    """완료 조건을 검사한 결과와, 조건까지 모자란 정도(0이면 만족)를 돌려준다."""
    lines, missing, play = [], 0, None
    if not plan.min_length <= len(numbers) <= plan.max_length:
        lines.append({"ok": False, "text": f"배열 길이가 {len(numbers)}개라서 조건과 다릅니다"})
        missing += 1000
    for shape in plan.shapes:
        name, fits = SHAPES[shape]
        if not fits(numbers):
            lines.append({"ok": False, "text": f"{name} 배열이어야 합니다"})
            missing += 1000
    for c in plan.conditions:
        counts = {key: measure(key, numbers, target)[c.metric] for key in [c.algorithm, *c.rivals]}
        mine = counts[c.algorithm]
        closest = "none"
        if c.rivals:
            gaps = {key: counts[key] - mine if c.relation == "fewer_than_rival" else mine - counts[key] for key in c.rivals}
            closest = min(gaps, key=gaps.get)
            short = c.amount - gaps[closest]
        else:
            short = mine - c.amount if c.relation == "at_most" else c.amount - mine
        play = play or {"algorithm": c.algorithm, "rival": closest}
        missing += max(0, short)
        lines.append({"ok": short <= 0, "text": f"{METRICS[c.metric]}: "
                      + ", ".join(f"{ALGORITHMS[key]['name']} {v}번" for key, v in counts.items())})
    return {"ok": missing == 0, "lines": lines, "play": play}, missing


def verify_array(plan, numbers, target=None):
    """배열이 완료 조건을 만족하는지 검사한다. 알고리즘을 직접 실행하므로 AI의 주장과 상관없다."""
    return judge(plan, numbers, target)[0]


def verify_winner(plan, winner, samples):
    """samples는 [배열, 찾을 값] 목록. 직접 평균을 내어 winner가 1등(또는 공동 1등)인지 검사한다."""
    keys = [k for k, info in ALGORITHMS.items() if info["kind"] == plan.rank_kind]
    if winner not in keys:
        raise ValueError(f"{KINDS[plan.rank_kind]} 알고리즘 중에서 골라야 합니다")
    totals = {key: sum(measure(key, *sample)[plan.rank_metric] for sample in samples) for key in keys}
    ranking = sorted(keys, key=totals.get, reverse=plan.rank_by == "most")
    best, mine = totals[ranking[0]], totals[winner]
    ok = mine * 100 <= best * (100 + TIE) if plan.rank_by == "fewest" else mine * (100 + TIE) >= best * 100
    text = f"배열 {len(samples)}개의 평균 {METRICS[plan.rank_metric]}: " + ", ".join(
        f"{ALGORITHMS[key]['name']} {average(totals[key], len(samples)):.1f}번" for key in ranking)
    return {"ok": ok, "lines": [{"ok": ok, "text": text}],
            "play": {"algorithm": winner, "rival": next(k for k in ranking if k != winner)}}


# ---------- 도구 ----------

Why = Annotated[str, Field(description="이 도구를 쓰는 이유. 한국어 한 문장")]
Target = Annotated[Value | None, Field(description="탐색 알고리즘에서 찾을 값")]


class ArrayInput(BaseModel):
    pattern: Pattern
    length: Length
    why: Why


class RunInput(BaseModel):
    algorithm: Key
    numbers: Numbers
    target: Target = None
    why: Why


class CompareInput(BaseModel):
    algorithms: list[Key] = Field(min_length=2, max_length=5)
    numbers: Numbers
    target: Target = None
    why: Why


class SearchInput(BaseModel):
    pattern: Pattern
    length: Length
    tries: int = Field(ge=1, le=100, description="시험할 배열 수")
    why: Why


class SurveyInput(BaseModel):
    algorithms: list[Key] = Field(min_length=1, max_length=5)
    pattern: Pattern
    length: Length
    count: int = Field(ge=10, le=100, description="평균을 낼 배열 수")
    why: Why


class SubmitInput(BaseModel):
    numbers: Numbers
    target: Target = None
    why: str = Field(description="이 배열이 조건을 만족하는 까닭. 학생이 이해할 한국어 2~3문장")


class WinnerInput(BaseModel):
    algorithm: Key
    why: str = Field(description="이 알고리즘이 1등인 까닭. 잰 평균을 들어 학생이 이해할 한국어 2~3문장")


def make_array(pattern, length):
    if pattern == "same":
        return [random.randint(1, 99)] * length
    if pattern == "few_values":
        return random.choices(random.sample(range(1, 100), 3), k=length)
    numbers = random.sample(range(1, 100), length)
    if pattern != "random":
        numbers.sort(reverse=pattern == "reversed")
    if pattern == "nearly_sorted":
        i = random.randrange(length - 1)
        numbers[i], numbers[i + 1] = numbers[i + 1], numbers[i]
    if pattern == "small_last":
        numbers.append(numbers.pop(0))
    return numbers


def make_samples(pattern, lengths, count):
    """[배열, 찾을 값] 목록. 찾을 값은 배열 안에서 고른다."""
    arrays = [make_array(pattern, random.randint(*lengths)) for _ in range(count)]
    return [[numbers, random.choice(numbers)] for numbers in arrays]


TOOLS = {
    "make_array": (ArrayInput, "원하는 모양의 배열 하나를 만든다. " + ", ".join(f"{k} {v}" for k, v in PATTERNS.items())),
    "run_algorithm": (RunInput, "알고리즘 하나를 배열에 실행해 비교 횟수와 쓰기 횟수를 잰다"),
    "compare_algorithms": (CompareInput, "같은 배열로 알고리즘 2~5개를 실행해 횟수를 견준다"),
    "search_arrays": (SearchInput, "한 가지 모양의 배열을 여러 개 만들어 시험하고, 완료 조건에 가장 가까운 배열을 돌려준다"),
    "survey": (SurveyInput, "배열을 여러 개 만들어 알고리즘마다 평균 횟수를 잰다"),
    "submit_answer": (SubmitInput, "완료 조건을 만족하는 배열을 찾았을 때 제출한다. 서버가 다시 실행해 검증한다"),
    "submit_winner": (WinnerInput, "1등 알고리즘을 제출한다. 서버가 새 배열로 다시 재서 검증한다"),
}
TOOLS_FOR = {
    "find": ["make_array", "run_algorithm", "compare_algorithms", "search_arrays", "submit_answer"],
    "rank": ["survey", "make_array", "compare_algorithms", "submit_winner"],
}


def use_tool(plan, name, args):
    """제출을 뺀 도구를 실행한다."""
    if name == "make_array":
        return {"numbers": make_array(args.pattern, args.length)}
    if name == "run_algorithm":
        return measure(args.algorithm, args.numbers, args.target)
    if name == "compare_algorithms":
        return {key: measure(key, args.numbers, args.target) for key in args.algorithms}
    if name == "search_arrays":
        best = None
        for numbers, target in make_samples(args.pattern, (args.length, args.length), args.tries):
            if ALGORITHMS[plan.conditions[0].algorithm]["kind"] == "sort":
                target = None
            result, missing = judge(plan, numbers, target)
            if best is None or missing < best[0]:
                best = missing, {"numbers": numbers, "target": target, "satisfied": result["ok"],
                                 "lines": [line["text"] for line in result["lines"]]}
            if result["ok"]:
                break
        return best[1]
    samples = make_samples(args.pattern, (args.length, args.length), args.count)
    averages = {}
    for key in args.algorithms:
        counts = [measure(key, *sample) for sample in samples]
        averages[key] = {metric: average(sum(c[metric] for c in counts), len(samples)) for metric in METRICS}
    return {"averages": averages}


# ---------- 실행 ----------

RUN_SYSTEM = """당신은 알고리즘 실험 Agent입니다. 도구로 실험해 완료 조건을 만족하는 답을 찾습니다.

- 추측하지 말고 도구로 잰 숫자를 보고 다음 실험을 정합니다. 한 번 실패한 배열을 다시 시험하지 않습니다.
- 탐색 알고리즘에는 target을 꼭 넣습니다.

배열을 찾는 실험
- 먼저 까닭이 있는 배열을 직접 시험합니다. 조건이 여러 개라 맞추기 어려우면 search_arrays로 여러 모양을 넓게 찾아봅니다.
- 조건을 만족하는 배열을 확인하면 바로 submit_answer로 제출합니다. 검증에 실패하면 결과를 보고 다른 배열을 찾습니다.

1등을 가리는 실험
- survey로 겨룰 알고리즘을 모두 잽니다. 완료 조건의 배열 모양과 길이 범위를 지키고, 길이가 범위이면 짧은 쪽과 긴 쪽을 함께 확인합니다.
- 잰 평균을 근거로 submit_winner로 제출합니다."""


def tool_config(names):
    return {
        "system_instruction": RUN_SYSTEM,
        "tools": [{"function_declarations": [
            {"name": name, "description": TOOLS[name][1], "parameters_json_schema": TOOLS[name][0].model_json_schema()}
            for name in names
        ]}],
        "tool_config": {"function_calling_config": {"mode": "ANY"}},  # 매번 도구를 쓰게 한다
        "automatic_function_calling": {"disable": True},
    }


def submit(plan, name, args):
    """제출한 답을 검증해, 화면에 보여 줄 답과 검증 결과를 돌려준다."""
    if name == "submit_answer":
        return {"answer": None, "numbers": args.numbers, "target": args.target, **verify_array(plan, args.numbers, args.target)}
    samples = make_samples(plan.rank_pattern, (plan.min_length, plan.max_length), SAMPLES)
    check = verify_winner(plan, args.algorithm, samples)
    numbers, target = samples[0]
    return {"answer": ALGORITHMS[args.algorithm]["name"], "numbers": numbers,
            "target": target if plan.rank_kind == "search" else None, **check}


def run(goal, plan, client=None, before_call=lambda: None):
    """승인된 계획을 실행하며 일어난 일을 하나씩 내보낸다. before_call은 AI를 부르기 직전에 불린다."""
    client = client or tutor.make_client()
    names = TOOLS_FOR[plan.experiment]
    contents = [types.Content(role="user", parts=[types.Part(text="\n".join([
        f"목표: {goal}", f"완료 조건: {plan.condition}", "승인된 계획:", *(f"- {s}" for s in plan.steps),
        f"AI 호출은 최대 {MAX_TURNS}번입니다.",
    ]))])]
    config = tool_config(names)
    used, surveyed = 0, False
    for _ in range(MAX_TURNS):
        before_call()
        with tutor.readable_errors():
            response = client.models.generate_content(model=tutor.MODEL, contents=contents, config=config)
        calls = response.function_calls or []
        if not calls:
            raise tutor.TutorError("Agent가 다음 행동을 정하지 못했습니다. 다시 실행해 주세요.")
        contents.append(response.candidates[0].content)  # 받은 그대로 돌려줘야 대화가 이어진다
        replies = []
        for call in calls:
            used += 1
            if used > MAX_TOOL_CALLS:
                yield {"type": "done", "ok": False, "text": f"도구를 {MAX_TOOL_CALLS}번 썼지만 완료 조건을 만족하는 답을 찾지 못했습니다."}
                return
            event = {"type": "tool", "name": call.name, "input": dict(call.args or {})}
            try:
                if call.name not in names:
                    raise ValueError("없는 도구입니다")
                args = TOOLS[call.name][0].model_validate(call.args or {})
                event["input"] = args.model_dump(exclude_none=True)
                if call.name.startswith("submit"):
                    if call.name == "submit_winner" and not surveyed:
                        raise ValueError("제출하기 전에 survey로 먼저 재야 합니다")
                    result = submit(plan, call.name, args)
                    yield {"type": "check", **result}
                    if result["ok"]:
                        yield {"type": "done", "text": args.why, **result}
                        return
                    # 순위 문제는 검증 결과가 곧 정답이라서 Agent에게 알려 주지 않는다
                    hint = {"hint": "1등이 아닙니다. 다시 재 보세요"} if plan.experiment == "rank" else {"lines": result["lines"]}
                    replies.append((call, {"verified": False, **hint}))
                    continue
                output = use_tool(plan, call.name, args)
                surveyed = surveyed or call.name == "survey"
            except ValueError as e:  # pydantic의 ValidationError도 ValueError다
                output = {"error": "입력이 올바르지 않습니다: " + (e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e))}
            yield {**event, "output": output}
            replies.append((call, output))
        contents.append(types.Content(role="user", parts=[
            types.Part(function_response=types.FunctionResponse(id=call.id, name=call.name, response=output))
            for call, output in replies
        ]))
    yield {"type": "done", "ok": False, "text": f"AI를 {MAX_TURNS}번 불렀지만 완료 조건을 만족하는 답을 찾지 못했습니다."}
