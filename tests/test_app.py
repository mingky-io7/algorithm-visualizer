import json

import pytest
from fastapi.testclient import TestClient

import app as app_module
import limits
import tutor
from app import app

client = TestClient(app)
CHAT = {"algorithm": "bubble", "numbers": [3, 1, 2], "step": 0, "question": "왜 바꿔요?"}


def test_page_opens():
    res = client.get("/")
    assert res.status_code == 200
    assert "알고리즘" in res.text


def test_algorithm_list():
    items = client.get("/api/algorithms").json()
    assert len(items) == 7
    assert all("func" not in item for item in items)


def test_run():
    res = client.post("/api/run", json={"algorithm": "quick", "numbers": [3, 1, 2]})
    assert res.json()["steps"][-1]["array"] == [1, 2, 3]


@pytest.mark.parametrize("body", [
    {"algorithm": "없는정렬", "numbers": [1, 2]},
    {"algorithm": "bubble", "numbers": [1]},
    {"algorithm": "bubble", "numbers": [1, 100]},
    {"algorithm": "bubble", "numbers": list(range(1, 18))},
    {"algorithm": "binary", "numbers": [1, 2]},
])
def test_run_rejects_bad_input(body):
    assert client.post("/api/run", json=body).status_code == 422


def test_chat_streams_answer(monkeypatch):
    sent = []

    def fake(messages):
        sent.extend(messages)
        yield "더 큰 값을 "
        yield "뒤로 보내요."

    monkeypatch.setattr(tutor, "stream_answer", fake)
    history = [{"role": "user", "content": "안녕"}, {"role": "assistant", "content": "안녕하세요"}]
    res = client.post("/api/chat", json={**CHAT, "history": history})
    events = [json.loads(line) for line in res.text.splitlines()]
    assert "".join(e["text"] for e in events) == "더 큰 값을 뒤로 보내요."
    assert sent[:2] == history
    assert "버블 정렬" in sent[2]["content"]
    assert "왜 바꿔요?" in sent[2]["content"]


def test_chat_reports_tutor_error(monkeypatch):
    def fake(messages):
        yield "잠깐"
        raise tutor.TutorError("연결 실패")

    monkeypatch.setattr(tutor, "stream_answer", fake)
    events = [json.loads(line) for line in client.post("/api/chat", json=CHAT).text.splitlines()]
    assert events == [{"text": "잠깐"}, {"error": "연결 실패"}]


def test_chat_rejects_unknown_step():
    assert client.post("/api/chat", json={**CHAT, "step": 9999}).status_code == 422


QUIZ = tutor.Quiz(question="문제", choices=["가", "나", "다", "라"], answer=1, explanation="해설")


def test_quiz(monkeypatch):
    monkeypatch.setattr(tutor, "make_quiz", lambda algorithm, asked: QUIZ)
    res = client.post("/api/quiz", json={"algorithm": "merge"})
    assert res.json() == QUIZ.model_dump()


def test_quiz_error(monkeypatch):
    def fail(algorithm, asked):
        raise tutor.TutorError("실패")

    monkeypatch.setattr(tutor, "make_quiz", fail)
    res = client.post("/api/quiz", json={"algorithm": "merge"})
    assert res.status_code == 503
    assert res.json()["detail"] == "실패"


@pytest.fixture
def fake_ai(monkeypatch):
    monkeypatch.setattr(tutor, "make_quiz", lambda algorithm, asked: QUIZ)
    monkeypatch.setattr(tutor, "stream_answer", lambda messages: iter(["답"]))
    monkeypatch.setattr(app_module, "limiter", limits.Limiter())


def quiz_status(ip="1.1.1.1"):
    return client.post("/api/quiz", json={"algorithm": "merge"}, headers={"X-Forwarded-For": ip}).status_code


def test_public_server_limits_ai(monkeypatch, fake_ai):
    monkeypatch.setenv("AI_LIMIT", "on")
    assert [quiz_status() for _ in range(5)] == [200] * 5
    # 퀴즈로 다 쓰면 채팅도 막히고, 다른 방문자와 시각화는 그대로 된다
    assert client.post("/api/chat", json=CHAT, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    assert quiz_status("2.2.2.2") == 200
    assert client.post("/api/run", json={"algorithm": "quick", "numbers": [2, 1]}).status_code == 200


def test_local_server_has_no_limit(monkeypatch, fake_ai):
    monkeypatch.delenv("AI_LIMIT", raising=False)
    assert [quiz_status() for _ in range(8)] == [200] * 8
