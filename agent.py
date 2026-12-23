"""알고리즘 실험 Agent.

목표를 받아 계획을 세우고(plan), 사람이 승인하면 도구를 골라 쓰며 실험한다(run).
완료 여부는 AI의 말이 아니라 verify()가 알고리즘을 직접 다시 실행해 정한다.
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

Key = Literal[tuple(ALGORITHMS)]
Value = Annotated[int, Field(ge=1, le=99)]
Numbers = Annotated[list[Value], Field(min_length=2, max_length=16)]
METRICS = {"compare": "비교 횟수", "write": "쓰기 횟수"}


# ---------- 계획과 완료 조건 ----------

class Plan(BaseModel):
    possible: bool = Field(description="배열을 찾아 숫자로 확인할 수 있는 목표이면 true")
    reason: str = Field(description="possible이 false인 이유. 가능하면 목표를 한 문장으로 다시 쓴 것")
    algorithm: Key
    metric: Literal["compare", "write"]
    relation: Literal["fewer_than_rival", "more_than_rival", "at_most", "at_least"]
    rival: Literal[("none", *ALGORITHMS)] = Field(description="견줄 알고리즘. at_most와 at_least이면 none")
    amount: int = Field(ge=0, le=500, description="rival과의 최소 차이(1 이상), 또는 at_most/at_least의 기준 횟수")
    min_length: int = Field(ge=2, le=16)
    max_length: int = Field(ge=2, le=16)
    steps: list[str] = Field(min_length=1, max_length=5, description="실험 순서. 한국어 짧은 문장")

    @model_validator(mode="after")
    def check(self):
        if not self.possible:
            return self
        if self.min_length > self.max_length:
            raise ValueError("배열 길이 범위가 거꾸로입니다")
        kind = ALGORITHMS[self.algorithm]["kind"]
        if kind == "search" and self.metric == "write":
            raise ValueError("탐색은 쓰기를 하지 않습니다")
        if self.relation.endswith("rival"):
            if self.rival in ("none", self.algorithm) or ALGORITHMS[self.rival]["kind"] != kind:
                raise ValueError("같은 종류의 다른 알고리즘과 견주어야 합니다")
            if self.amount < 1:
                raise ValueError("차이는 1 이상이어야 합니다")
        else:
            self.rival = "none"
        return self

    @property
    def condition(self):
        """사람이 승인하고 verify()가 검사하는 완료 조건. AI의 글이 아니라 값에서 만든다."""
        length = (f"숫자 {self.min_length}개" if self.min_length == self.max_length
                  else f"숫자 {self.min_length}~{self.max_length}개")
        name, metric = ALGORITHMS[self.algorithm]["name"], METRICS[self.metric]
        if self.rival != "none":
            word = "적다" if self.relation == "fewer_than_rival" else "많다"
            return f"{length} 배열에서 {name}의 {metric}가 {ALGORITHMS[self.rival]['name']}보다 {self.amount}번 이상 {word}"
        word = "이하" if self.relation == "at_most" else "이상"
        return f"{length} 배열에서 {name}의 {metric}가 {self.amount}번 {word}이다"


PLAN_SYSTEM = """당신은 알고리즘 실험을 설계하는 Agent입니다. 학생의 목표를, 배열을 찾아 숫자로 확인할 수 있는 실험 계획으로 바꿉니다.

- 측정할 수 있는 것은 비교 횟수(compare)와 쓰기 횟수(write)뿐입니다. "빠르다, 느리다"는 비교 횟수로 봅니다.
- 배열은 1~99 정수 2~16개입니다. 학생이 개수를 말하지 않으면 6~10개로 합니다.
- 두 알고리즘을 견줄 때는 정렬끼리, 탐색끼리만 됩니다. 학생이 차이를 말하지 않으면 amount는 1입니다.
- "가장 느린 배열"처럼 최대나 최소를 찾는 목표는 이론으로 알 수 있는 횟수를 기준으로 at_least나 at_most를 씁니다. 예: 퀵 정렬의 최대 비교 횟수는 n(n-1)/2이므로 8개면 28.
- 목표가 이루어질지는 실험으로 확인할 일이니 미리 판단하지 않습니다. 이상하거나 어려워 보여도 횟수로 확인할 수 있으면 possible은 true입니다. 배열의 상태에 따라 단순한 알고리즘이 더 적게 비교할 수도 있습니다.
- 선형 탐색과 이진 탐색도 견줄 수 있습니다. 이진 탐색을 실행할 때는 배열을 자동으로 정렬합니다.
- possible이 false인 경우는 알고리즘 횟수와 관계없는 목표뿐입니다(날씨, 코드 작성 부탁 등). 이유를 쉬운 한국어로 씁니다.
- steps에는 어떤 배열을 왜 시험할지 적습니다. 답이 되는 배열을 미리 적지 않습니다."""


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


# ---------- 도구 ----------

class RunInput(BaseModel):
    algorithm: Key
    numbers: Numbers
    target: Value | None = Field(default=None, description="탐색 알고리즘에서 찾을 값")
    why: str = Field(description="이 도구를 쓰는 이유. 한국어 한 문장")


class CompareInput(BaseModel):
    first: Key
    second: Key
    numbers: Numbers
    target: Value | None = Field(default=None, description="탐색 알고리즘에서 찾을 값")
    why: str = Field(description="이 도구를 쓰는 이유. 한국어 한 문장")


class ArrayInput(BaseModel):
    pattern: Literal["sorted", "reversed", "nearly_sorted", "random", "same"]
    length: int = Field(ge=2, le=16)
    why: str = Field(description="이 도구를 쓰는 이유. 한국어 한 문장")


class SubmitInput(BaseModel):
    numbers: Numbers
    target: Value | None = Field(default=None, description="탐색 알고리즘에서 찾을 값")
    why: str = Field(description="이 배열이 조건을 만족하는 까닭. 학생이 이해할 한국어 2~3문장")


def measure(algorithm, numbers, target):
    return run_steps(algorithm, numbers, target)[-1]["counts"]


def make_array(pattern, length):
    if pattern == "same":
        return [random.randint(1, 99)] * length
    numbers = random.sample(range(1, 100), length)
    if pattern != "random":
        numbers.sort(reverse=pattern == "reversed")
    if pattern == "nearly_sorted":
        i = random.randrange(length - 1)
        numbers[i], numbers[i + 1] = numbers[i + 1], numbers[i]
    return numbers


TOOLS = {
    "make_array": (ArrayInput, "원하는 모양의 배열을 만든다. sorted 정렬됨, reversed 역순, nearly_sorted 거의 정렬됨, random 무작위, same 모두 같은 값"),
    "run_algorithm": (RunInput, "알고리즘 하나를 배열에 실행해 비교 횟수와 쓰기 횟수를 잰다"),
    "compare_algorithms": (CompareInput, "같은 배열로 두 알고리즘을 실행해 횟수를 견준다"),
    "submit_answer": (SubmitInput, "완료 조건을 만족하는 배열을 찾았을 때 제출한다. 서버가 다시 실행해 검증한다"),
}


def use_tool(name, args):
    """제출을 뺀 도구를 실행한다."""
    if name == "make_array":
        return {"numbers": make_array(args.pattern, args.length)}
    if name == "run_algorithm":
        return measure(args.algorithm, args.numbers, args.target)
    return {key: measure(key, args.numbers, args.target) for key in (args.first, args.second)}


def verify(plan, numbers, target=None):
    """완료 조건을 검사한다. 알고리즘을 직접 실행하므로 AI의 주장과 상관없다."""
    counts = {plan.algorithm: measure(plan.algorithm, numbers, target)[plan.metric]}
    mine = counts[plan.algorithm]
    if plan.rival != "none":
        other = counts[plan.rival] = measure(plan.rival, numbers, target)[plan.metric]
        gap = other - mine if plan.relation == "fewer_than_rival" else mine - other
        ok = gap >= plan.amount
    else:
        ok = mine <= plan.amount if plan.relation == "at_most" else mine >= plan.amount
    length_ok = plan.min_length <= len(numbers) <= plan.max_length
    return {
        "ok": ok and length_ok,
        "length_ok": length_ok,
        "counts": [{"algorithm": key, "name": ALGORITHMS[key]["name"], "value": v} for key, v in counts.items()],
        "metric": METRICS[plan.metric],
    }


# ---------- 실행 ----------

RUN_SYSTEM = """당신은 알고리즘 실험 Agent입니다. 도구로 배열을 만들고 실행해 보면서 완료 조건을 만족하는 배열을 찾습니다.

- 추측하지 말고 도구로 잰 숫자를 보고 다음 실험을 정합니다. 한 번 실패한 배열을 다시 시험하지 않습니다.
- 조건을 만족하는 배열을 확인하면 바로 submit_answer로 제출합니다. 검증에 실패하면 결과를 보고 다른 배열을 찾습니다.
- 탐색 알고리즘에는 target을 꼭 넣습니다."""


def tool_config():
    return {
        "system_instruction": RUN_SYSTEM,
        "tools": [{"function_declarations": [
            {"name": name, "description": text, "parameters_json_schema": model.model_json_schema()}
            for name, (model, text) in TOOLS.items()
        ]}],
        "tool_config": {"function_calling_config": {"mode": "ANY"}},  # 매번 도구를 쓰게 한다
        "automatic_function_calling": {"disable": True},
    }


def run(goal, plan, client=None, before_call=lambda: None):
    """승인된 계획을 실행하며 일어난 일을 하나씩 내보낸다. before_call은 AI를 부르기 직전에 불린다."""
    client = client or tutor.make_client()
    contents = [types.Content(role="user", parts=[types.Part(text="\n".join([
        f"목표: {goal}", f"완료 조건: {plan.condition}", "승인된 계획:", *(f"- {s}" for s in plan.steps),
        f"AI 호출은 최대 {MAX_TURNS}번입니다.",
    ]))])]
    config = tool_config()
    used = 0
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
                yield {"type": "done", "ok": False, "text": f"도구를 {MAX_TOOL_CALLS}번 썼지만 조건을 만족하는 배열을 찾지 못했습니다."}
                return
            event = {"type": "tool", "name": call.name, "input": dict(call.args or {})}
            try:
                if call.name not in TOOLS:
                    raise ValueError("없는 도구입니다")
                args = TOOLS[call.name][0].model_validate(call.args or {})
                event["input"] = args.model_dump(exclude_none=True)
                if call.name == "submit_answer":
                    check = verify(plan, args.numbers, args.target)
                    yield {"type": "check", "numbers": args.numbers, "target": args.target, **check}
                    if check["ok"]:
                        yield {"type": "done", "ok": True, "numbers": args.numbers, "target": args.target,
                               "text": args.why, "check": check}
                        return
                    replies.append((call, {"verified": False, **check}))
                    continue
                output = use_tool(call.name, args)
            except ValueError as e:  # pydantic의 ValidationError도 ValueError다
                output = {"error": "입력이 올바르지 않습니다: " + (e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e))}
            yield {**event, "output": output}
            replies.append((call, output))
        contents.append(types.Content(role="user", parts=[
            types.Part(function_response=types.FunctionResponse(id=call.id, name=call.name, response=output))
            for call, output in replies
        ]))
    yield {"type": "done", "ok": False, "text": f"AI를 {MAX_TURNS}번 불렀지만 조건을 만족하는 배열을 찾지 못했습니다."}
