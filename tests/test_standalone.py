"""서버 없이 여는 HTML이 서버와 같은 결과를 내는지 확인한다."""
import json
import random
import shutil
import subprocess

import pytest

import agent
import build_html
from algorithms import ALGORITHMS, run


def test_built_file_is_up_to_date():
    assert build_html.OUTPUT.read_text(encoding="utf-8") == build_html.build(), "python build_html.py를 다시 실행하세요"


def test_no_api_key_inside():
    html = build_html.build()
    assert "AIza" not in html and "AQ." not in html


def cases():
    rng = random.Random(3)
    runs = [[key, rng.choices(range(1, top), k=rng.randint(2, 16)), rng.randint(1, top)]
            for key in ALGORITHMS for top in (6, 99) for _ in range(25)]
    checks = []
    while len(checks) < 200:
        algorithm, rival = rng.choices(list(ALGORITHMS), k=2)
        plan = {"possible": True, "reason": "", "algorithm": algorithm, "rival": rng.choice([rival, "none"]),
                "metric": rng.choice(["compare", "write"]), "amount": rng.randint(0, 30), "steps": ["x"],
                "relation": rng.choice(["fewer_than_rival", "more_than_rival", "at_most", "at_least"]),
                "min_length": rng.randint(2, 9), "max_length": rng.randint(2, 16)}
        checks.append([plan, rng.choices(range(1, 30), k=rng.randint(2, 16)), rng.randint(1, 30)])
    return {"runs": runs, "checks": checks}


def expected(given):
    def check(raw, numbers, target):
        try:
            plan = agent.Plan(**raw)
        except ValueError:
            return None  # 계획이 잘못되면 두 쪽 모두 거절해야 한다
        return [plan.condition, agent.verify(plan, numbers, target)]

    result = {"runs": [run(*case) for case in given["runs"]], "checks": [check(*case) for case in given["checks"]]}
    return json.loads(json.dumps(result))


# 브라우저와 node에서 똑같이 쓸 수 있는 비교용 코드
HARNESS = """
(given, info) => ({
  runs: given.runs.map((c) => runSteps(...c)),
  checks: given.checks.map(([raw, numbers, target]) => {
    let plan;
    try { plan = checkPlan(raw, info); } catch { return null; }
    return [conditionText(plan, info), verifyPlan(plan, numbers, target, info)];
  }),
})"""


@pytest.mark.skipif(not shutil.which("node"), reason="node가 있는 곳(GitHub 자동 테스트)에서만 확인한다")
def test_javascript_matches_python():
    given = cases()
    info = {key: {"name": v["name"], "kind": v["kind"]} for key, v in ALGORITHMS.items()}
    code = (build_html.read("standalone/core.js")
            + "\nconst [given, info] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            + f"\nprocess.stdout.write(JSON.stringify(({HARNESS})(given, info)));")
    out = subprocess.run(["node", "-e", code], input=json.dumps([given, info]), capture_output=True,
                         text=True, encoding="utf-8", check=True).stdout
    want = expected(given)
    assert any(want["checks"]) and None in want["checks"]
    assert json.loads(out) == want
