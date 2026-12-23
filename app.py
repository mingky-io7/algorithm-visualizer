"""알고리즘 시각화 웹 서버. 실행: python app.py"""
import json
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import algorithms
import tutor

BASE = Path(__file__).parent
STATIC = BASE / "static"

load_dotenv(BASE / ".env")  # GEMINI_API_KEY를 읽는다

app = FastAPI(title="알고리즘 시각화")

Value = Annotated[int, Field(ge=1, le=99)]
Numbers = Annotated[list[Value], Field(min_length=2, max_length=16)]
AlgorithmKey = Literal[tuple(algorithms.ALGORITHMS)]


class RunRequest(BaseModel):
    algorithm: AlgorithmKey
    numbers: Numbers
    target: Value | None = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class ChatRequest(RunRequest):
    question: str = Field(min_length=1, max_length=500)
    step: int = Field(ge=0)
    history: list[ChatMessage] = Field(default=[], max_length=20)


def run_or_422(req):
    try:
        return algorithms.run(req.algorithm, req.numbers, req.target)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/algorithms")
def list_algorithms():
    return [
        {"key": key, **{k: v for k, v in info.items() if k != "func"}}
        for key, info in algorithms.ALGORITHMS.items()
    ]


@app.post("/api/run")
def run_algorithm(req: RunRequest):
    return {"steps": run_or_422(req)}


@app.post("/api/chat")
def chat(req: ChatRequest):
    """답변을 한 줄에 JSON 하나씩(NDJSON) 보낸다."""
    steps = run_or_422(req)
    if req.step >= len(steps):
        raise HTTPException(422, "없는 단계입니다")
    current = steps[req.step]
    messages = tutor.build_messages(
        req.question,
        [m.model_dump() for m in req.history],
        {"algorithm": req.algorithm, "numbers": req.numbers, "target": req.target,
         "step": req.step + 1, "total": len(steps),
         "array": current["array"], "message": current["message"]},
    )

    def events():
        try:
            for text in tutor.stream_answer(messages):
                yield json.dumps({"text": text}, ensure_ascii=False) + "\n"
        except tutor.TutorError as e:
            yield json.dumps({"error": str(e)}, ensure_ascii=False) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
