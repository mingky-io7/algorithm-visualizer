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
CONDITION = {"algorithm": "bubble", "metric": "compare", "relation": "fewer_than_rival", "rival": "quick", "amount": 1}
PLAN = {"possible": True, "reason": "목표", "experiment": "find", "conditions": [CONDITION], "shapes": [],
        "min_length": 4, "max_length": 8, "steps": ["정렬된 배열을 시험한다"],
        "rank_kind": "sort", "rank_metric": "compare", "rank_by": "fewest", "rank_pattern": "random"}
RANK = {**PLAN, "experiment": "rank", "conditions": []}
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


def one(**changes):
    """조건 하나만 바꾼 계획."""
    return {"conditions": [{**CONDITION, **changes}]}


def run(*turns, **plan):
    client, seen = scripted(*turns)
    return list(agent.run("목표", agent.Plan(**{**PLAN, **plan}), client)), seen


# ---------- 도구와 완료 조건 ----------

def test_agent_uses_tool_then_finishes_after_verification():
    events, seen = run([("compare_algorithms", {"algorithms": ["bubble", "quick"], "numbers": GOOD, "why": "확인"})],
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
    (one(amount=6), GOOD, None, True),
    (one(amount=7), GOOD, None, False),
    ({"min_length": 6}, GOOD, None, False),  # 횟수는 맞지만 길이가 다르다
    (one(relation="more_than_rival"), BAD, None, True),
    (one(algorithm="quick", relation="at_least", amount=10), GOOD, None, True),
    (one(algorithm="quick", relation="at_most", amount=9), GOOD, None, False),
    (one(algorithm="linear", rival="binary"), GOOD, 1, True),
    (one(algorithm="linear", rival="binary"), GOOD, 5, False),
    # 모든 정렬과 견주기: 정렬된 배열에서 삽입은 버블과 같은 4번이라 1등이 아니다
    (one(algorithm="insertion", rival="all"), GOOD, None, False),
    (one(algorithm="insertion", rival="all"), [2, 1, 3, 4, 5], None, True),
    # 조건 여러 개는 모두 만족해야 한다
    ({"conditions": [CONDITION, {**CONDITION, "metric": "write"}]}, GOOD, None, True),
    ({"conditions": [CONDITION, {**CONDITION, "metric": "write", "relation": "more_than_rival"}]}, GOOD, None, False),
    # 배열 모양
    ({"shapes": ["sorted", "distinct"]}, GOOD, None, True),
    ({"shapes": ["unsorted"]}, GOOD, None, False),
    ({"shapes": ["duplicates"]}, GOOD, None, False),
    ({"shapes": ["reversed"]}, GOOD, None, False),
])
def test_verify_array(plan, numbers, target, ok):
    assert agent.verify_array(agent.Plan(**{**PLAN, **plan}), numbers, target)["ok"] is ok


def test_play_picks_the_closest_rival():
    plan = agent.Plan(**{**PLAN, **one(algorithm="quick", relation="more_than_rival", rival="all")})
    assert agent.verify_array(plan, GOOD)["play"] == {"algorithm": "quick", "rival": "selection"}  # 둘 다 10번


@pytest.mark.parametrize("bad", [
    one(rival="none"), one(rival="bubble"), one(rival="binary"), one(amount=0), {"min_length": 9}, {"conditions": []},
    one(algorithm="linear", rival="binary", metric="write"),
    {"conditions": [CONDITION, {**CONDITION, "algorithm": "linear", "rival": "binary"}]},
    {"conditions": [CONDITION] * 4}, {"shapes": ["sorted", "unsorted"]}, {"shapes": ["distinct", "duplicates"]},
    {**RANK, "rank_kind": "search", "rank_metric": "write"},
])
def test_impossible_plans_are_rejected(bad):
    with pytest.raises(ValidationError):
        agent.Plan(**{**PLAN, **bad})


@pytest.mark.parametrize("pattern", agent.PATTERNS)
def test_make_array(pattern):
    for length in (2, 16):
        numbers = agent.make_array(pattern, length)
        assert len(numbers) == length and all(1 <= n <= 99 for n in numbers)


def test_search_arrays_returns_verified_best():
    args = {"length": 6, "tries": 30, "why": "x"}
    events, _ = run([("search_arrays", {"pattern": "sorted", **args}), ("search_arrays", {"pattern": "small_last", **args})],
                    [submit(GOOD)])
    found, missed = (e["output"] for e in events[:2])
    assert found["satisfied"] and found["numbers"] == sorted(found["numbers"])
    assert not missed["satisfied"] and "버블 정렬" in missed["lines"][0]


# ---------- 평균으로 1등 가리기 ----------

SURVEY = ("survey", {"algorithms": ["bubble", "merge", "quick"], "pattern": "random", "length": 8, "count": 20, "why": "x"})


def winner(key):
    return ("submit_winner", {"algorithm": key, "why": "까닭"})


def test_rank_accepts_true_winner_and_hides_answer_after_wrong_one():
    events, seen = run([SURVEY], [winner("bubble")], [winner("merge")], **{**RANK, "min_length": 16, "max_length": 16})
    assert [(e["type"], e.get("ok")) for e in events] == [("tool", None), ("check", False), ("check", True), ("done", True)]
    assert events[-1]["answer"] == "병합 정렬" and events[-1]["play"]["algorithm"] == "merge"
    reply = seen[2]["contents"][4]["parts"][0]["functionResponse"]["response"]
    assert reply["verified"] is False and "병합" not in json.dumps(reply, ensure_ascii=False)


def test_rank_needs_measurement_first():
    events, _ = run([winner("merge")], [SURVEY], [winner("merge")], **{**RANK, "min_length": 16, "max_length": 16})
    assert "먼저 재야" in events[0]["output"]["error"]
    assert events[-1]["ok"]


def test_rank_average_tie_and_wrong_kind():
    plan = agent.Plan(**RANK)
    check = agent.verify_winner(plan, "insertion", [[GOOD, None]])  # 버블과 삽입이 똑같이 4번이다
    assert check["ok"] and "삽입 정렬 4.0번" in check["lines"][0]["text"]
    assert not agent.verify_winner(plan, "merge", [[GOOD, None]])["ok"]
    with pytest.raises(ValueError, match="정렬 알고리즘"):
        agent.verify_winner(plan, "linear", [[GOOD, 1]])


def test_each_experiment_offers_only_its_tools():
    events, seen = run([winner("bubble")], [submit(GOOD)])
    assert "없는 도구" in events[0]["output"]["error"]
    names = [d["name"] for d in seen[0]["tools"][0]["functionDeclarations"]]
    assert "submit_winner" not in names and "submit_answer" in names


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
