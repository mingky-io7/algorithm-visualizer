"""실험 Agent 테스트. 가짜 HTTP 응답으로 진짜 SDK 코드를 통과시킨다."""
import json

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_tutor import make_client

import agent
import app as app_module
import limits
import tutor

web = TestClient(app_module.app)
PLAN = {"possible": True, "reason": "목표", "algorithm": "bubble", "metric": "compare",
        "relation": "fewer_than_rival", "rival": "quick", "amount": 1, "min_length": 4, "max_length": 8,
        "steps": ["정렬된 배열을 시험한다"]}
GOOD, BAD = [1, 2, 3, 4, 5], [5, 1, 4, 2, 3]  # 버블 4번 < 퀵 10번 / 버블이 더 많다


def scripted(*turns):
    """차례마다 도구 호출 목록을 돌려주는 가짜 Gemini와, 받은 요청 목록."""
    seen, queue = [], list(turns)

    def handler(request):
        seen.append(json.loads(request.content))
        turn = queue.pop(0) if len(queue) > 1 else queue[0]
        parts = [{"functionCall": {"name": n, "args": a}, "thoughtSignature": "c2ln"} for n, a in turn]
        return httpx2.Response(200, json={"candidates": [
            {"content": {"role": "model", "parts": parts or [{"text": "음"}]}, "finishReason": "STOP"}]})

    return make_client(handler), seen


def submit(numbers):
    return ("submit_answer", {"numbers": numbers, "why": "까닭"})


def run(*turns, **plan):
    client, seen = scripted(*turns)
    return list(agent.run("목표", agent.Plan(**{**PLAN, **plan}), client)), seen


# ---------- 도구와 완료 조건 ----------

def test_agent_uses_tool_then_finishes_after_verification():
    events, seen = run([("compare_algorithms", {"first": "bubble", "second": "quick", "numbers": GOOD, "why": "확인"})],
                       [submit(GOOD)])
    assert [e["type"] for e in events] == ["tool", "check", "done"]
    assert events[0]["output"] == {"bubble": {"compare": 4, "write": 0}, "quick": {"compare": 10, "write": 28}}
    assert events[-1]["ok"] and events[-1]["numbers"] == GOOD
    # 도구 결과와, 받은 메시지(서명 포함)를 그대로 돌려준다
    history = seen[1]["contents"]
    assert history[1]["parts"][0]["thoughtSignature"]
    assert history[2]["parts"][0]["functionResponse"]["response"]["bubble"]["compare"] == 4


def test_false_claim_is_rejected_and_agent_tries_again():
    events, seen = run([submit(BAD)], [submit(GOOD)])
    assert [(e["type"], e["ok"]) for e in events] == [("check", False), ("check", True), ("done", True)]
    assert seen[1]["contents"][2]["parts"][0]["functionResponse"]["response"]["verified"] is False


def test_agent_stops_at_turn_limit():
    events, seen = run([submit(BAD)])
    assert len(seen) == agent.MAX_TURNS
    assert events[-1]["type"] == "done" and not events[-1]["ok"]


def test_agent_stops_at_tool_limit():
    events, _ = run([("make_array", {"pattern": "random", "length": 5, "why": "x"})] * 7)
    assert sum(e["type"] == "tool" for e in events) == agent.MAX_TOOL_CALLS
    assert not events[-1]["ok"]


@pytest.mark.parametrize("call", [
    ("delete_everything", {}),
    ("run_algorithm", {"algorithm": "bubble", "numbers": [1, 500], "why": "x"}),
    ("run_algorithm", {"algorithm": "binary", "numbers": [1, 2], "why": "찾을 값이 없다"}),
])
def test_bad_tool_call_becomes_an_error_result(call):
    events, _ = run([call], [submit(GOOD)])
    assert "error" in events[0]["output"]
    assert events[-1]["ok"]


def test_no_tool_call_is_reported():
    with pytest.raises(tutor.TutorError, match="다음 행동"):
        run([])


@pytest.mark.parametrize("plan, numbers, target, ok", [
    ({}, GOOD, None, True),
    ({}, BAD, None, False),
    ({"amount": 6}, GOOD, None, True),
    ({"amount": 7}, GOOD, None, False),
    ({"min_length": 6}, GOOD, None, False),  # 횟수는 맞지만 길이가 다르다
    ({"relation": "more_than_rival"}, BAD, None, True),
    ({"algorithm": "quick", "relation": "at_least", "amount": 10}, GOOD, None, True),
    ({"algorithm": "quick", "relation": "at_most", "amount": 9}, GOOD, None, False),
    ({"algorithm": "linear", "rival": "binary"}, GOOD, 1, True),
    ({"algorithm": "linear", "rival": "binary"}, GOOD, 5, False),
])
def test_verify(plan, numbers, target, ok):
    assert agent.verify(agent.Plan(**{**PLAN, **plan}), numbers, target)["ok"] is ok


@pytest.mark.parametrize("bad", [{"rival": "none"}, {"rival": "bubble"}, {"rival": "binary"}, {"amount": 0},
                                 {"min_length": 9}, {"algorithm": "linear", "rival": "binary", "metric": "write"}])
def test_impossible_plans_are_rejected(bad):
    with pytest.raises(ValidationError):
        agent.Plan(**{**PLAN, **bad})


@pytest.mark.parametrize("pattern", ["sorted", "reversed", "nearly_sorted", "random", "same"])
def test_make_array(pattern):
    for length in (2, 16):
        numbers = agent.make_array(pattern, length)
        assert len(numbers) == length and all(1 <= n <= 99 for n in numbers)


# ---------- 사람의 승인 ----------

@pytest.fixture
def fake_agent(monkeypatch):
    ran = []

    def fake_run(goal, plan, before_call):
        before_call()
        ran.append(goal)
        yield {"type": "done", "ok": False, "text": "끝"}

    monkeypatch.setattr(agent, "make_plan", lambda goal, feedback, previous: agent.Plan(**PLAN))
    monkeypatch.setattr(agent, "run", fake_run)
    monkeypatch.setattr(app_module, "limiter", limits.Limiter())
    return ran


def ask_plan(**extra):
    return web.post("/api/agent/plan", json={"goal": "목표", **extra}).json()


def approve(plan_id):
    return web.post("/api/agent/run", json={"plan_id": plan_id})


def test_planning_does_not_run_and_approval_works_once(fake_agent):
    plan = ask_plan()
    assert "버블 정렬의 비교 횟수가 퀵 정렬보다 1번 이상 적다" in plan["condition"]
    assert fake_agent == []
    assert approve(plan["plan_id"]).status_code == 200
    assert fake_agent == ["목표"]
    assert approve(plan["plan_id"]).status_code == 409
    assert fake_agent == ["목표"]


def test_unapproved_plan_never_runs(fake_agent):
    assert approve("지어낸-번호").status_code == 409
    old = ask_plan()
    ask_plan(plan_id=old["plan_id"], feedback="8개로")  # 고치면 이전 계획은 무효가 된다
    assert approve(old["plan_id"]).status_code == 409
    assert fake_agent == []


def test_impossible_goal_has_nothing_to_approve(monkeypatch):
    monkeypatch.setattr(agent, "make_plan", lambda *a: agent.Plan(**{**PLAN, "possible": False, "reason": "안 됨"}))
    assert ask_plan() == {"possible": False, "reason": "안 됨"}


def test_every_ai_call_counts_toward_daily_limit(monkeypatch, fake_agent):
    monkeypatch.setenv("AI_LIMIT", "on")
    monkeypatch.setattr(app_module, "limiter", limits.Limiter(per_day=2))
    plan = ask_plan()  # 1번
    res = approve(plan["plan_id"])  # 2번, 실행 중 AI를 부르려 하면 한도를 넘는다
    assert "오늘 준비된" in json.loads(res.text)["error"]
    assert fake_agent == []
