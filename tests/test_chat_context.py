"""AI에게 보내는 화면 상태에 앞뒤 단계가 바르게 들어가는지 확인한다."""
import pytest
from fastapi.testclient import TestClient

import algorithms
import app as app_module
import tutor

web = TestClient(app_module.app)
NUMBERS = [38, 12, 71]
STEPS = algorithms.run("bubble", NUMBERS)


@pytest.mark.parametrize("step", [0, 1, len(STEPS) - 1])
def test_neighbor_steps_are_sent(monkeypatch, step):
    sent = []
    monkeypatch.setattr(tutor, "stream_answer", lambda messages: sent.extend(messages) or iter(["답"]))
    res = web.post("/api/chat", json={"algorithm": "bubble", "numbers": NUMBERS, "question": "왜?", "step": step})
    assert res.status_code == 200
    text = sent[-1]["content"]
    assert f"현재 단계에서 한 일: {STEPS[step]['message']}" in text
    assert f"현재 배열: {STEPS[step]['array']}" in text
    assert ("직전 단계" in text) is (step > 0)
    if step:
        assert f"직전 단계의 배열: {STEPS[step - 1]['array']}" in text
    assert ("다음 단계에서 할 일" in text) is (step < len(STEPS) - 1)
