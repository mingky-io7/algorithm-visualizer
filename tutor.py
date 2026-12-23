"""Gemini에게 알고리즘 질문을 보내고 답을 조각조각 받아 온다."""
import os

import httpx
import httpx2
from google import genai
from google.genai import errors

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


def stream_answer(messages, client=None):
    """답변 텍스트를 받는 대로 내보낸다. 실패하면 TutorError를 발생시킨다."""
    if client is None:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise TutorError("AI 도우미를 쓰려면 Gemini API 키가 필요합니다. README의 설정 방법을 확인해 주세요.")
        client = genai.Client(api_key=key)

    # Gemini는 AI의 역할 이름으로 assistant 대신 model을 쓴다
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages
    ]
    reason = None
    try:
        for chunk in client.models.generate_content_stream(
            model=MODEL, contents=contents, config={"system_instruction": SYSTEM},
        ):
            if chunk.text:
                yield chunk.text
            if chunk.candidates and chunk.candidates[0].finish_reason:
                reason = chunk.candidates[0].finish_reason.name
    except errors.APIError as e:
        if e.code in (401, 403) or "API key" in (e.message or ""):
            raise TutorError("Gemini API 키가 올바르지 않습니다. .env 파일을 확인해 주세요.") from e
        if e.code == 429:
            raise TutorError("무료 사용 한도에 도달했습니다. 잠시 뒤에 다시 물어봐 주세요.") from e
        raise TutorError(f"Gemini 서버가 오류를 보냈습니다({e.code}). 잠시 뒤에 다시 시도해 주세요.") from e
    except (httpx.HTTPError, httpx2.HTTPError) as e:
        raise TutorError("Gemini 서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from e
    if reason != "STOP":
        raise TutorError("답변이 완성되지 않았습니다. 질문을 바꿔서 다시 물어봐 주세요.")
