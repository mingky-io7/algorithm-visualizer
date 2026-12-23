"""서버 없이 더블클릭으로 열리는 HTML 파일 하나를 만든다. 실행: python build_html.py

화면은 static/을 그대로 쓰고, 지시문과 형식은 파이썬 코드에서 뽑는다.
static/, standalone/, 파이썬 코드를 고치면 다시 실행해야 한다.
"""
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

import agent
import tutor
from algorithms import ALGORITHMS

BASE = Path(__file__).parent
OUTPUT = BASE / "algorithm-visualizer.html"
KEY_FILE = BASE / "my-key.js"  # .gitignore에 있어 GitHub에 올라가지 않는다


def data():
    return {
        "algorithms": [{"key": key, **{k: v for k, v in info.items() if k != "func"}} for key, info in ALGORITHMS.items()],
        "model": tutor.MODEL,
        "prompts": {"chat": tutor.SYSTEM, "quiz": tutor.QUIZ_SYSTEM, "plan": agent.PLAN_SYSTEM, "run": agent.RUN_SYSTEM},
        "schemas": {"quiz": tutor.Quiz.model_json_schema(), "plan": agent.Plan.model_json_schema()},
        "tools": [{"name": name, "description": text.replace("서버가", "프로그램이"), "parametersJsonSchema": model.model_json_schema()}
                  for name, (model, text) in agent.TOOLS.items()],
        "toolsFor": agent.TOOLS_FOR,
        "limits": {"turns": agent.MAX_TURNS, "tools": agent.MAX_TOOL_CALLS},
        "topics": tutor.QUIZ_TOPICS,
    }


def read(path):
    return (BASE / path).read_text(encoding="utf-8")


def script(code):
    if "</script" in code.lower():
        raise ValueError("스크립트 안에 </script가 있으면 HTML이 깨집니다")
    return f"<script>\n{code}</script>"


def build():
    html = read("static/index.html")
    html = html.replace('<link rel="stylesheet" href="/static/style.css">', f"<style>\n{read('static/style.css')}</style>")
    offline = f"const DATA = {json.dumps(data(), ensure_ascii=False).replace('</', '<\\/')};\n" + read("standalone/offline.js")
    parts = {"app.js": [read("standalone/core.js"), offline, read("static/app.js")]}
    # offline.js는 화면 요소를 찾는 $를 app.js에서 빌려 쓰지만, 누른 뒤에만 쓰므로 먼저 와도 된다
    html = re.sub(r'<script src="/static/(\w+\.js)"></script>',
                  lambda m: "\n".join(script(code) for code in parts.get(m[1], [read(f"static/{m[1]}")])), html)
    if "/static/" in html:
        raise ValueError("아직 서버 파일을 가리키는 곳이 있습니다")
    return html


if __name__ == "__main__":
    OUTPUT.write_text(build(), encoding="utf-8", newline="\n")
    print(f"만들었습니다: {OUTPUT}")
    load_dotenv(BASE / ".env")
    if key := os.environ.get("GEMINI_API_KEY"):
        KEY_FILE.write_text(f"window.MY_GEMINI_KEY = {json.dumps(key)};\n", encoding="utf-8")
        print(f"내 컴퓨터에서만 쓸 키 파일도 만들었습니다: {KEY_FILE} (다른 사람에게 보내지 마세요)")
