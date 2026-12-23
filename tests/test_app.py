import json

import pytest
from fastapi.testclient import TestClient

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
