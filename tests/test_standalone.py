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


def test_key_file_is_never_uploaded():
    assert build_html.KEY_FILE.name in build_html.read(".gitignore").splitlines()


def random_plan(rng):
    """올바른 계획과 잘못된 계획이 섞여 나온다."""
    pool = rng.choice([[k for k in ALGORITHMS if ALGORITHMS[k]["kind"] == kind] for kind in ("sort", "sort", "search")]
                      + [list(ALGORITHMS)])
    conditions = [{
        "algorithm": rng.choice(pool), "rival": rng.choice([*pool, "all", "none"]),
        "metric": rng.choice(["compare", "compare", "write"]), "amount": rng.randint(0, 12),
        "relation": rng.choice(["fewer_than_rival", "more_than_rival", "at_most", "at_least"]),
    } for _ in range(rng.choice([0, 1, 1, 1, 2, 3]))]
    return {
        "possible": True, "reason": "", "experiment": rng.choice(["find", "find", "rank"]), "conditions": conditions,
        "shapes": rng.sample(list(agent.SHAPES), rng.choice([0, 0, 1, 2])), "steps": ["x"],
        "min_length": rng.randint(2, 9), "max_length": rng.randint(2, 16),
        "rank_kind": rng.choice(["sort", "search"]), "rank_metric": rng.choice(["compare", "write"]),
        "rank_by": rng.choice(["fewest", "most"]), "rank_pattern": rng.choice(list(agent.PATTERNS)),
    }


def cases():
    rng = random.Random(3)
    runs = [[key, rng.choices(range(1, top), k=rng.randint(2, 16)), rng.randint(1, top)]
            for key in ALGORITHMS for top in (6, 99) for _ in range(25)]
    checks = []
    for _ in range(500):
        samples = []
        for _ in range(rng.randint(1, 8)):
            numbers = rng.choices(range(1, 30), k=rng.randint(2, 16))
            samples.append([sorted(numbers) if rng.random() < .3 else numbers, rng.randint(1, 30)])
        plan = random_plan(rng)
        same = [k for k in ALGORITHMS if ALGORITHMS[k]["kind"] == plan["rank_kind"]]
        checks.append([plan, rng.choice(same if rng.random() < .8 else list(ALGORITHMS)), samples])
    return {"runs": runs, "checks": checks}


def expected(given):
    def check(raw, winner, samples):
        try:
            plan = agent.Plan(**raw)
            if plan.experiment == "rank":
                return [plan.condition, agent.verify_winner(plan, winner, samples)]
        except ValueError:
            return None  # 계획이나 답이 잘못되면 두 쪽 모두 거절해야 한다
        return [plan.condition, *agent.judge(plan, *samples[0])]

    result = {"runs": [run(*case) for case in given["runs"]], "checks": [check(*case) for case in given["checks"]]}
    return json.loads(json.dumps(result))


# 브라우저와 node에서 똑같이 쓸 수 있는 비교용 코드
HARNESS = """
(given, info) => ({
  runs: given.runs.map((c) => runSteps(...c)),
  checks: given.checks.map(([raw, winner, samples]) => {
    let plan;
    try {
      plan = checkPlan(raw, info);
      if (plan.experiment === "rank") return [conditionText(plan, info), verifyWinner(plan, winner, samples, info)];
    } catch { return null; }
    return [conditionText(plan, info), ...judge(plan, ...samples[0], info)];
  }),
})"""


def test_cases_cover_every_kind():
    given = cases()
    want = expected(given)["checks"]
    results = [(c[0]["experiment"], w[1]["ok"]) for c, w in zip(given["checks"], want) if w]
    assert None in want
    for kind in ("find", "rank"):
        assert results.count((kind, True)) >= 10 and results.count((kind, False)) >= 10


@pytest.mark.skipif(not shutil.which("node"), reason="node가 있는 곳(GitHub 자동 테스트)에서만 확인한다")
def test_javascript_matches_python():
    given = cases()
    info = {key: {"name": v["name"], "kind": v["kind"]} for key, v in ALGORITHMS.items()}
    code = (build_html.read("standalone/core.js")
            + "\nconst [given, info] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            + f"\nprocess.stdout.write(JSON.stringify(({HARNESS})(given, info)));")
    out = subprocess.run(["node", "-e", code], input=json.dumps([given, info]), capture_output=True,
                         text=True, encoding="utf-8", check=True).stdout
    assert json.loads(out) == expected(given)
