"""Gemini에게 알고리즘 질문을 보내고 답을 조각조각 받아 온다."""
import os
import random
from contextlib import contextmanager

import httpx
import httpx2
from google import genai
from google.genai import errors
from pydantic import BaseModel, Field, ValidationError, field_validator

from algorithms import ALGORITHMS

MODEL = "gemini-3.5-flash-lite"

SYSTEM = """당신은 알고리즘 시각화 웹사이트의 학습 도우미입니다. 상대는 프로그래밍을 막 배우기 시작한 학생입니다.

- 한국어로, 쉬운 말로 답합니다. 보통 3~5문장이면 충분합니다.
- 함께 전달되는 화면 상태(알고리즘, 배열, 현재 단계)의 실제 숫자를 예로 들어 설명합니다.
- 화면이 일반 텍스트로 표시되므로 마크다운 기호나 표를 쓰지 않습니다.
- 알고리즘이나 프로그래밍과 관계없는 질문은 짧게 사양하고 학습 주제로 안내합니다."""


class TutorError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""


def build_messages(question, history, context):
    """이전 대화 뒤에 화면 상태를 붙인 새 질문을 더한다."""
    info = ALGORITHMS[context["algorithm"]]
    lines = [
        "<화면 상태>",
        f"알고리즘: {info['name']}",
        f"처음 배열: {context['numbers']}",
    ]
    if info["kind"] == "search":
        lines.append(f"찾는 값: {context['target']}")
    lines += [
        f"현재 단계: {context['step']} / {context['total']}",
        f"현재 배열: {context['array']}",
        f"단계 설명: {context['message']}",
        "코드:",
        info["code"],
        "</화면 상태>",
        "",
        question,
    ]
    return [*history, {"role": "user", "content": "\n".join(lines)}]


def make_client():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise TutorError("AI 기능을 쓰려면 Gemini API 키가 필요합니다. README의 설정 방법을 확인해 주세요.")
    return genai.Client(api_key=key)


@contextmanager
def readable_errors():
    """Gemini 오류를 사용자가 읽을 수 있는 TutorError로 바꾼다."""
    try:
        yield
    except errors.APIError as e:
        if e.code in (401, 403) or "API key" in (e.message or ""):
            raise TutorError("Gemini API 키가 올바르지 않습니다. 서버의 키 설정을 확인해 주세요.") from e
        if e.code == 429:
            raise TutorError("Gemini 무료 사용 한도에 도달했습니다. 잠시 뒤에 다시 시도해 주세요.") from e
        raise TutorError(f"Gemini 서버가 오류를 보냈습니다({e.code}). 잠시 뒤에 다시 시도해 주세요.") from e
    except (httpx.HTTPError, httpx2.HTTPError) as e:
        raise TutorError("Gemini 서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from e


def stream_answer(messages, client=None):
    """답변 텍스트를 받는 대로 내보낸다. 실패하면 TutorError를 발생시킨다."""
    client = client or make_client()
    # Gemini는 AI의 역할 이름으로 assistant 대신 model을 쓴다
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages
    ]
    reason = None
    with readable_errors():
        for chunk in client.models.generate_content_stream(
            model=MODEL, contents=contents, config={"system_instruction": SYSTEM},
        ):
            if chunk.text:
                yield chunk.text
            if chunk.candidates and chunk.candidates[0].finish_reason:
                reason = chunk.candidates[0].finish_reason.name
    if reason != "STOP":
        raise TutorError("답변이 완성되지 않았습니다. 질문을 바꿔서 다시 물어봐 주세요.")


def generate_json(prompt, system, model, failure, client=None):
    """model 형식에 맞는 답을 받는다. 형식이 틀리면 한 번만 다시 요청한다."""
    client = client or make_client()
    for _ in range(2):
        with readable_errors():
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config={
                    "system_instruction": system,
                    "response_mime_type": "application/json",
                    "response_json_schema": model.model_json_schema(),
                },
            )
        try:
            return model.model_validate_json(response.text or "")
        except ValidationError:
            continue
    raise TutorError(failure)


# ---------- 퀴즈 ----------

QUIZ_SYSTEM = """당신은 알고리즘을 처음 배우는 학생에게 객관식 문제를 내는 선생님입니다.

- 주어진 <자료>만으로 답을 확인할 수 있는 문제를 한국어로 하나 냅니다.
- 보기 4개 중 정답은 정확히 하나여야 합니다. 나머지 셋은 어떤 경우에도 틀린 내용이어야 합니다. 예를 들어 정답이 변수 이름이면, 그 변수가 가질 수 있는 숫자를 다른 보기로 쓰지 않습니다.
- 학생에게는 <자료>가 보이지 않으므로 "제시된 자료"라는 말을 쓰지 않고, 코드를 물을 때는 해당 줄을 문제에 적습니다.
- 해설은 왜 그 답이 맞는지 2~3문장으로 설명합니다. 보기 순서는 나중에 섞이므로 보기의 번호를 말하지 않습니다.
- 마크다운 기호를 쓰지 않습니다."""

QUIZ_TOPICS = ["알고리즘이 동작하는 방식", "시간 복잡도와 추가 메모리", "코드의 특정 줄이 하는 일",
               "작은 배열에 적용했을 때 첫 비교에서 일어나는 일"]


class Quiz(BaseModel):
    question: str = Field(min_length=1)
    choices: list[str] = Field(min_length=4, max_length=4)
    answer: int = Field(ge=0, le=3, description="정답 보기의 위치. 첫 번째 보기가 0")
    explanation: str = Field(min_length=1)

    @field_validator("choices")
    @classmethod
    def choices_are_different(cls, choices):
        if len({c.strip() for c in choices}) != 4 or not all(c.strip() for c in choices):
            raise ValueError("보기가 비었거나 겹칩니다")
        return choices


def make_quiz(algorithm, asked=(), client=None):
    """객관식 문제 하나를 만든다."""
    info = ALGORITHMS[algorithm]
    c = info["complexity"]
    lines = [
        "<자료>",
        f"알고리즘: {info['name']}",
        f"설명: {info['summary']}",
        f"시간 복잡도: 최선 {c['best']}, 평균 {c['average']}, 최악 {c['worst']}",
        f"추가 메모리: {c['space']}",
        "코드:",
        info["code"],
        "</자료>",
        f"주제: {random.choice(QUIZ_TOPICS)}",
    ]
    if asked:
        lines += ["이미 낸 문제이니 다른 내용으로 내세요:", *(f"- {q}" for q in asked)]
    quiz = generate_json("\n".join(lines), QUIZ_SYSTEM, Quiz, "문제를 만들지 못했습니다. 다시 시도해 주세요.", client)
    # AI는 정답을 특정 위치에 몰아 두는 경향이 있어 보기를 섞는다
    correct = quiz.choices[quiz.answer]
    random.shuffle(quiz.choices)
    quiz.answer = quiz.choices.index(correct)
    return quiz
