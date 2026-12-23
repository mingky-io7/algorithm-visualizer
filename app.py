"""알고리즘 시각화 웹 서버. 실행: python app.py"""
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import agent
import algorithms
import limits
import tutor

BASE = Path(__file__).parent
STATIC = BASE / "static"

load_dotenv(BASE / ".env")  # GEMINI_API_KEY를 읽는다

app = FastAPI(title="알고리즘 시각화")
limiter = limits.Limiter()
plans = agent.PlanStore()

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


class QuizRequest(BaseModel):
    algorithm: AlgorithmKey
    asked: list[Annotated[str, Field(max_length=500)]] = Field(default=[], max_length=5)


class PlanRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=300)
    feedback: str | None = Field(default=None, max_length=300)
    plan_id: str | None = Field(default=None, max_length=64)


class ApproveRequest(BaseModel):
    plan_id: str = Field(max_length=64)


def limit_ai(request: Request):
    """공개 서버(AI_LIMIT=on)에서만 AI 사용 횟수를 센다."""
    if os.environ.get("AI_LIMIT") != "on":
        return
    # 배포 서버 앞에는 중계 서버가 있어서, 방문자 주소는 이 헤더에 담겨 온다.
    # 헤더는 꾸며 낼 수 있으므로 하루 전체 제한이 마지막 안전장치다.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    visitor = forwarded or (request.client.host if request.client else "unknown")
    try:
        limiter.use(visitor)
    except limits.LimitExceeded as e:
        raise HTTPException(429, str(e)) from e


def ndjson(events):
    """일어난 일을 한 줄에 JSON 하나씩 보낸다. 중간에 난 오류도 한 줄로 알린다."""
    def lines():
        try:
            for event in events:
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except (tutor.TutorError, limits.LimitExceeded) as e:
            yield json.dumps({"error": str(e)}, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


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


@app.post("/api/chat", dependencies=[Depends(limit_ai)])
def chat(req: ChatRequest):
    steps = run_or_422(req)
    if req.step >= len(steps):
        raise HTTPException(422, "없는 단계입니다")
    current = steps[req.step]
    before = steps[req.step - 1] if req.step else None
    after = steps[req.step + 1] if req.step + 1 < len(steps) else None
    messages = tutor.build_messages(
        req.question,
        [m.model_dump() for m in req.history],
        {"algorithm": req.algorithm, "numbers": req.numbers, "target": req.target,
         "step": req.step + 1, "total": len(steps),
         "array": current["array"], "message": current["message"],
         "before": before and (before["array"], before["message"]), "after": after and after["message"]},
    )

    return ndjson({"text": text} for text in tutor.stream_answer(messages))


@app.post("/api/quiz", dependencies=[Depends(limit_ai)])
def quiz(req: QuizRequest) -> tutor.Quiz:
    try:
        return tutor.make_quiz(req.algorithm, req.asked)
    except tutor.TutorError as e:
        raise HTTPException(503, str(e)) from e


@app.post("/api/agent/plan", dependencies=[Depends(limit_ai)])
def agent_plan(req: PlanRequest):
    """목표를 실험 계획으로 바꾼다. 여기서는 실험하지 않고, 사람의 승인을 기다린다."""
    waiting = plans.take(req.plan_id) if req.plan_id else None  # 고쳐 달라고 한 계획은 버린다
    try:
        plan = agent.make_plan(req.goal, req.feedback, waiting[1] if waiting else None)
    except tutor.TutorError as e:
        raise HTTPException(503, str(e)) from e
    if not plan.possible:
        return {"possible": False, "reason": plan.reason}
    return {"possible": True, "plan_id": plans.add(req.goal, plan), "condition": plan.condition,
            "steps": plan.steps, "experiment": plan.experiment,
            "tools": {name: agent.TOOLS[name][1] for name in agent.TOOLS_FOR[plan.experiment]},
            "max_turns": agent.MAX_TURNS}


@app.post("/api/agent/run", dependencies=[Depends(limit_ai)])
def agent_run(req: ApproveRequest):
    """승인된 계획만 실행한다. 승인을 기다리던 계획이 아니면 거절한다."""
    waiting = plans.take(req.plan_id)
    if not waiting:
        raise HTTPException(409, "승인할 계획이 없습니다. 계획을 다시 만들어 주세요.")
    count = limiter.use_extra if os.environ.get("AI_LIMIT") == "on" else lambda: None
    return ndjson(agent.run(*waiting, before_call=count))


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
