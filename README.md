# 알고리즘 한 걸음씩

[![테스트](https://github.com/mingky-io7/algorithm-visualizer/actions/workflows/test.yml/badge.svg)](https://github.com/mingky-io7/algorithm-visualizer/actions/workflows/test.yml)

정렬과 탐색 알고리즘이 입체 블록으로 움직이는 과정을 한 단계씩 보여 주고, 막히는 부분은 AI에게 물어볼 수 있는 학습용 웹사이트입니다.

![퀵 정렬 화면](docs/screenshot.png)

## 기능

- **도전 모드**: 알고리즘이 다음에 할 행동을 직접 맞히는 게임. 하트 3개로 시작하고, 연속으로 맞히면 점수가 커짐
- **레벨과 배지**: 도전, 퀴즈, 끝까지 보기로 경험치를 모으고 배지 8개를 수집(기록은 내 브라우저에만 저장)
- **알고리즘 7가지**: 버블, 선택, 삽입, 병합, 퀵 정렬과 선형, 이진 탐색
- **단계별 재생**: 재생, 이전, 다음, 속도 조절, 원하는 단계로 이동
- **코드 연결**: 지금 실행 중인 파이썬 코드 줄을 강조하고, 단계마다 한국어 설명을 표시
- **직접 입력**: 원하는 숫자나 무작위 숫자로 실행
- **두 알고리즘 비교**: 같은 숫자로 나란히 재생하고, 비교 횟수와 쓰기 횟수를 겨룸
- **AI 도우미**: 지금 보고 있는 배열과 단계를 Gemini에게 함께 보내, 화면에 맞는 설명을 받음
- **AI 퀴즈**: 보고 있는 알고리즘으로 객관식 문제를 만들고, 바로 채점해 해설을 보여 줌
- **편의 기능**: 효과음 켜고 끄기, 키보드 조작(스페이스, ← →, 도전 답은 1~3), 다크 모드, 휴대폰 화면

![도전 모드 화면](docs/challenge.png)

![두 알고리즘 비교 화면](docs/compare.png)

## 실행 방법

Python 3.12에서 확인했습니다. Windows PowerShell 기준입니다.

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

브라우저에서 http://127.0.0.1:8000 을 엽니다. 끝낼 때는 터미널에서 Ctrl+C를 누릅니다.

### AI 도우미 설정 (선택)

설정하지 않아도 시각화와 비교는 모두 쓸 수 있습니다. AI 도우미와 퀴즈는 Gemini API의 무료 등급으로 동작합니다.

1. [Google AI Studio](https://aistudio.google.com/api-keys)에서 API 키를 만듭니다.
2. `.env.example`을 복사해 `.env` 파일을 만들고 키를 적습니다.

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   ```
   GEMINI_API_KEY=발급받은 키
   ```

3. 서버를 다시 켭니다.

`.env`는 `.gitignore`에 있어서 GitHub에 올라가지 않습니다. 무료 등급은 사용량 제한이 있고, 입력한 내용이 Google 제품 개선에 쓰일 수 있으니 개인정보는 적지 마세요.

## 테스트

```powershell
.venv\Scripts\python -m pytest
```

GitHub에 코드를 올릴 때마다 자동으로도 실행됩니다. AI 테스트는 가짜 응답을 쓰므로 키가 필요 없고 사용료도 나오지 않습니다. 주로 확인하는 것은 다음과 같습니다.

- 모든 알고리즘의 결과가 올바른지
- 화면에 보여 주는 코드를 실제로 실행해도 같은 결과가 나오는지
- "확정"으로 표시한 자리가 정말 최종 위치인지
- 도전 모드의 정답이 알고리즘의 실제 다음 행동과 같은지
- 비교·쓰기 횟수가 손으로 센 값과 같은지
- 형식이 틀린 AI 퀴즈를 걸러 내는지, 사용 횟수 제한이 맞게 동작하는지
- 잘못된 입력과 AI 오류를 제대로 처리하는지

## 배포

[Render](https://render.com)에서 Blueprint로 이 저장소를 연결하면 `render.yaml` 설정으로 배포됩니다. `GEMINI_API_KEY`는 Render 화면에서 직접 입력합니다.

공개 서버에서는 `AI_LIMIT=on`으로 AI 사용을 한 사람당 1분에 5번, 전체 하루 200번으로 제한합니다. 횟수는 메모리에 저장하므로 서버가 다시 켜지면 초기화됩니다. 무료 서버는 15분 동안 접속이 없으면 잠들고, 다음 첫 접속은 1분쯤 걸립니다.

## 구조

| 파일 | 역할 |
|---|---|
| `algorithms.py` | 알고리즘을 실행하며 단계를 기록 |
| `tutor.py` | Gemini API 호출과 오류 처리 |
| `limits.py` | 공개 서버의 AI 사용 횟수 제한 |
| `app.py` | FastAPI 서버 |
| `static/` | 화면(HTML, CSS, JavaScript) |
| `tests/` | pytest 테스트 |
| `.github/workflows/test.yml` | GitHub 자동 테스트 |
| `render.yaml` | Render 배포 설정 |

브라우저가 숫자를 보내면 서버가 알고리즘을 끝까지 실행해 모든 단계를 돌려주고, 브라우저는 그 단계를 순서대로 그립니다.
