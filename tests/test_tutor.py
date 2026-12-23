"""실제 API를 부르지 않고, 가짜 HTTP 응답으로 진짜 SDK 코드를 통과시킨다."""
import json

import httpx2
import pytest
from google import genai

import tutor

QUESTION = [{"role": "user", "content": "질문"}]


def make_client(handler):
    http = httpx2.Client(transport=httpx2.MockTransport(handler))
    return genai.Client(api_key="test", http_options={"httpx_client": http})


def sse(*candidates):
    body = "".join(f"data: {json.dumps({'candidates': [c]})}\n\n" for c in candidates)
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=body)


def part(text, reason=None):
    candidate = {"content": {"role": "model", "parts": [{"text": text}]}}
    return {**candidate, "finishReason": reason} if reason else candidate


def ask(handler, messages=QUESTION):
    return list(tutor.stream_answer(messages, make_client(handler)))


def test_answer_and_request_body():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen.update(json.loads(request.content))
        return sse(part("안녕"), part("하세요", "STOP"))

    history = [{"role": "user", "content": "1"}, {"role": "assistant", "content": "2"}]
    assert ask(handler, history + QUESTION) == ["안녕", "하세요"]
    assert tutor.MODEL in seen["url"]
    assert [c["role"] for c in seen["contents"]] == ["user", "model", "user"]
    assert seen["systemInstruction"]["parts"][0]["text"] == tutor.SYSTEM


@pytest.mark.parametrize("reason", ["SAFETY", "MAX_TOKENS"])
def test_unfinished_answer(reason):
    with pytest.raises(tutor.TutorError, match="완성되지"):
        ask(lambda r: sse(part("일부", reason)))


@pytest.mark.parametrize("status, message, expected", [
    (400, "API key not valid. Please pass a valid API key.", "키가 올바르지"),
    (403, "denied", "키가 올바르지"),
    (429, "quota", "무료 사용 한도"),
    (500, "x", "500"),
])
def test_api_errors(status, message, expected):
    body = {"error": {"code": status, "message": message, "status": "X"}}
    with pytest.raises(tutor.TutorError, match=expected):
        ask(lambda r: httpx2.Response(status, json=body))


def test_connection_error():
    def handler(request):
        raise httpx2.ConnectError("끊김")

    with pytest.raises(tutor.TutorError, match="연결하지 못했습니다"):
        ask(handler)


def test_missing_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(tutor.TutorError, match="키가 필요"):
        list(tutor.stream_answer(QUESTION))


# ---------- 퀴즈 ----------

QUIZ = {"question": "문제", "choices": ["가", "나", "다", "라"], "answer": 2, "explanation": "해설"}


def quiz_client(*bodies):
    """요청할 때마다 bodies를 차례로 돌려주는 클라이언트와, 받은 요청 목록."""
    seen, queue = [], list(bodies)

    def handler(request):
        seen.append(json.loads(request.content))
        text = queue.pop(0)
        text = text if isinstance(text, str) else json.dumps(text)
        return httpx2.Response(200, json={"candidates": [part(text, "STOP")]})

    return make_client(handler), seen


def test_quiz_keeps_right_answer_after_shuffle():
    for _ in range(10):
        client, seen = quiz_client(QUIZ)
        quiz = tutor.make_quiz("bubble", ["지난 문제"], client)
        assert quiz.choices[quiz.answer] == "다"
        assert sorted(quiz.choices) == sorted(QUIZ["choices"])
    prompt = seen[0]["contents"][0]["parts"][0]["text"]
    assert "버블 정렬" in prompt and "지난 문제" in prompt
    assert seen[0]["generationConfig"]["responseMimeType"] == "application/json"


BAD_QUIZZES = ["JSON 아님", {**QUIZ, "answer": 4}, {**QUIZ, "choices": ["가", "나"]},
               {**QUIZ, "choices": ["가", "가", "다", "라"]}]


@pytest.mark.parametrize("bad", BAD_QUIZZES)
def test_quiz_retries_once(bad):
    client, seen = quiz_client(bad, QUIZ)
    assert tutor.make_quiz("bubble", client=client).question == "문제"
    assert len(seen) == 2


def test_quiz_gives_up_after_two_bad_answers():
    client, seen = quiz_client("x", "y")
    with pytest.raises(tutor.TutorError, match="만들지 못했습니다"):
        tutor.make_quiz("bubble", client=client)
    assert len(seen) == 2


def test_quiz_api_error():
    body = {"error": {"code": 429, "message": "quota", "status": "X"}}
    with pytest.raises(tutor.TutorError, match="무료 사용 한도"):
        tutor.make_quiz("bubble", client=make_client(lambda r: httpx2.Response(429, json=body)))
