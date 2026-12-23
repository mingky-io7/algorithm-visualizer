// algorithms.py와 agent.py의 계산을 그대로 옮긴 것. 두 쪽의 결과가 같은지는 tests/test_standalone.py가 확인한다.

function fixJosa(message) {
  return message.replace(/(\d)(\]?)(을|은|이|와|과)\((를|는|가|과|와)\)/g, (_, digit, bracket, first, second) => {
    const [withFinal, withoutFinal] = first === "와" ? [second, first] : [first, second];
    return digit + bracket + ("013678".includes(digit) ? withFinal : withoutFinal);
  });
}

const range = (from, to) => Array.from({ length: Math.max(0, to - from) }, (_, i) => from + i);
const listText = (list) => `[${list.join(", ")}]`;

function runSteps(key, numbers, target = null) {
  const a = key === "binary" ? [...numbers].sort((x, y) => x - y) : [...numbers];
  const n = a.length;
  const c = { compare: 0, write: 0 };
  const steps = [];
  const step = (line, message, { marks = {}, done = [], active = null, ask = null } = {}) => steps.push({
    array: [...a], marks: { ...marks }, done: [...done].sort((x, y) => x - y), active, line,
    counts: { ...c }, message: fixJosa(message), ask,
  });
  const ask = (prompt, choices, answer, why) => ({ prompt: fixJosa(prompt), choices, answer: Number(answer), why: fixJosa(why) });
  const swap = (i, j) => { [a[i], a[j]] = [a[j], a[i]]; c.write += 2; };
  const all = range(0, n);

  const algorithms = {
    bubble() {
      const done = [];
      for (let end = n - 1; end > 0; end--) {
        let swapped = false;
        for (let i = 0; i < end; i++) {
          c.compare++;
          step(5, `${a[i]}와(과) ${a[i + 1]}을(를) 비교합니다.`, {
            marks: { [i]: "compare", [i + 1]: "compare" }, done,
            ask: ask("두 블록의 자리를 바꿀까요?", ["바꾼다", "그대로 둔다"], a[i] <= a[i + 1],
              `왼쪽 ${a[i]}이(가) 오른쪽 ${a[i + 1]}보다 클 때만 바꿉니다.`),
          });
          if (a[i] > a[i + 1]) {
            swap(i, i + 1);
            swapped = true;
            step(6, `왼쪽이 더 크므로 ${a[i]}와(과) ${a[i + 1]}의 자리를 바꿨습니다.`,
              { marks: { [i]: "swap", [i + 1]: "swap" }, done });
          }
        }
        done.push(end);
        if (!swapped) {
          step(9, "한 번도 바꾸지 않았으니 이미 정렬된 상태입니다.", { done: all });
          break;
        }
      }
      step(10, "정렬이 끝났습니다.", { done: all });
    },

    selection() {
      for (let start = 0; start < n - 1; start++) {
        const done = range(0, start);
        let smallest = start;
        for (let i = start + 1; i < n; i++) {
          c.compare++;
          step(5, `${a[i]}이(가) 현재 최솟값 ${a[smallest]}보다 작은지 비교합니다.`, {
            marks: { [smallest]: "pivot", [i]: "compare" }, done,
            ask: ask(`${a[i]}이(가) 새로운 최솟값일까요?`, ["새 최솟값이다", "아니다"], a[i] >= a[smallest],
              `지금까지의 최솟값 ${a[smallest]}보다 작을 때만 바뀝니다.`),
          });
          if (a[i] < a[smallest]) {
            smallest = i;
            step(6, `새로운 최솟값은 ${a[i]}입니다.`, { marks: { [i]: "pivot" }, done });
          }
        }
        swap(start, smallest);
        step(7, `최솟값 ${a[start]}을(를) ${start}번 자리에 놓았습니다.`,
          { marks: { [start]: "swap", [smallest]: "swap" }, done });
      }
      step(8, "정렬이 끝났습니다.", { done: all });
    },

    insertion() {
      for (let i = 1; i < n; i++) {
        let j = i;
        const active = [0, i];
        step(3, `${a[i]}을(를) 왼쪽의 정렬된 구간에 끼워 넣습니다.`, { marks: { [i]: "pivot" }, active });
        while (j > 0) {
          c.compare++;
          step(4, `${a[j - 1]}이(가) ${a[j]}보다 큰지 비교합니다.`, {
            marks: { [j - 1]: "compare", [j]: "pivot" }, active,
            ask: ask(`${a[j - 1]}을(를) 오른쪽으로 밀까요?`, ["한 칸 민다", "여기서 멈춘다"], a[j - 1] <= a[j],
              `왼쪽 ${a[j - 1]}이(가) 끼워 넣을 ${a[j]}보다 클 때만 밉니다.`),
          });
          if (a[j - 1] <= a[j]) break;
          swap(j - 1, j);
          step(5, `${a[j]}이(가) 더 크므로 오른쪽으로 한 칸 밀었습니다.`,
            { marks: { [j - 1]: "pivot", [j]: "swap" }, active });
          j--;
        }
      }
      step(7, "정렬이 끝났습니다.", { done: all });
    },

    merge() {
      const sort = (lo, hi) => {
        if (lo >= hi) return;
        const active = [lo, hi];
        const mid = Math.floor((lo + hi) / 2);
        step(6, `${lo}~${hi}번 구간을 ${lo}~${mid}번과 ${mid + 1}~${hi}번으로 나눕니다.`, { active });
        sort(lo, mid);
        sort(mid + 1, hi);
        const left = a.slice(lo, mid + 1);
        const right = a.slice(mid + 1, hi + 1);
        step(9, `정렬된 두 묶음 ${listText(left)}와(과) ${listText(right)}을(를) 합칩니다.`, { active });
        for (let k = lo; k <= hi; k++) {
          if (left.length && right.length) {
            c.compare++;
            step(11, `남은 왼쪽 묶음은 ${listText(left)}, 오른쪽 묶음은 ${listText(right)}입니다. 맨 앞 값끼리 비교합니다.`, {
              active,
              ask: ask(`${k}번 자리에 어느 값을 먼저 적을까요?`,
                [`왼쪽 묶음의 ${left[0]}`, `오른쪽 묶음의 ${right[0]}`], left[0] > right[0],
                "두 묶음의 맨 앞 값 중 작은 값을 먼저 적습니다. 같으면 왼쪽이 먼저입니다."),
            });
          }
          const fromLeft = !right.length || (left.length && left[0] <= right[0]);
          a[k] = (fromLeft ? left : right).shift();
          c.write++;
          step(fromLeft ? 12 : 14, `${fromLeft ? "왼쪽" : "오른쪽"} 묶음의 ${a[k]}을(를) ${k}번 자리에 적었습니다.`,
            { marks: { [k]: "swap" }, active });
        }
      };
      sort(0, n - 1);
      step(15, "정렬이 끝났습니다.", { done: all });
    },

    quick() {
      const done = [];
      const sort = (lo, hi) => {
        if (lo > hi) return;
        if (lo === hi) { done.push(lo); return; }
        const active = [lo, hi];
        const pivot = a[hi];
        step(6, `구간의 마지막 값 ${pivot}을(를) 기준(피벗)으로 정합니다.`, { marks: { [hi]: "pivot" }, done, active });
        let p = lo;
        for (let i = lo; i < hi; i++) {
          c.compare++;
          step(9, `${a[i]}이(가) 기준 ${pivot}보다 작은지 비교합니다.`, {
            marks: { [hi]: "pivot", [i]: "compare" }, done, active,
            ask: ask(`${a[i]}을(를) 왼쪽으로 보낼까요?`, ["왼쪽으로 보낸다", "그대로 둔다"], a[i] >= pivot,
              `기준 ${pivot}보다 작은 값만 왼쪽으로 보냅니다.`),
          });
          if (a[i] < pivot) {
            swap(i, p);
            step(10, `기준보다 작은 ${a[p]}을(를) 왼쪽 ${p}번 자리로 보냈습니다.`,
              { marks: { [hi]: "pivot", [i]: "swap", [p]: "swap" }, done, active });
            p++;
          }
        }
        swap(p, hi);
        done.push(p);
        step(12, `기준 ${pivot}의 자리가 ${p}번으로 확정됐습니다.`, { marks: { [p]: "swap" }, done, active });
        sort(lo, p - 1);
        sort(p + 1, hi);
      };
      sort(0, n - 1);
      step(15, "정렬이 끝났습니다.", { done: all });
    },

    linear() {
      for (let i = 0; i < n; i++) {
        c.compare++;
        step(3, `${i}번 값 ${a[i]}이(가) ${target}인지 확인합니다.`, {
          marks: { [i]: "compare" }, active: [i, n - 1],
          ask: ask("다음에는 무엇을 할까요?", ["찾았다", "다음 칸으로 간다"], a[i] !== target,
            `지금 값은 ${a[i]}, 찾는 값은 ${target}입니다.`),
        });
        if (a[i] === target) {
          step(4, `${target}을(를) ${i}번 자리에서 찾았습니다.`, { marks: { [i]: "found" } });
          return;
        }
      }
      step(5, `끝까지 확인했지만 ${target}은(는) 없습니다.`);
    },

    binary() {
      let [left, right] = [0, n - 1];
      step(2, "이진 탐색은 정렬된 배열이 필요해서, 먼저 오름차순으로 정렬해 두었습니다.", { active: [left, right] });
      while (left <= right) {
        const mid = Math.floor((left + right) / 2);
        c.compare++;
        step(5, `가운데 ${mid}번 값 ${a[mid]}을(를) ${target}과(와) 비교합니다.`, {
          marks: { [mid]: "compare" }, active: [left, right],
          ask: ask("다음에는 어디를 볼까요?", ["왼쪽 절반", "오른쪽 절반", "찾았다"], a[mid] === target ? 2 : a[mid] < target,
            `가운데 값은 ${a[mid]}, 찾는 값은 ${target}입니다. 작은 값은 왼쪽, 큰 값은 오른쪽에 있습니다.`),
        });
        if (a[mid] === target) {
          step(6, `${target}을(를) ${mid}번 자리에서 찾았습니다.`, { marks: { [mid]: "found" } });
          return;
        }
        const goRight = a[mid] < target;
        const message = goRight ? `${a[mid]}은(는) ${target}보다 작으니 왼쪽 절반을 버립니다.`
          : `${a[mid]}은(는) ${target}보다 크니 오른쪽 절반을 버립니다.`;
        if (goRight) left = mid + 1;
        else right = mid - 1;
        step(goRight ? 8 : 10, message, { active: left <= right ? [left, right] : null });
      }
      step(11, `남은 구간이 없습니다. ${target}은(는) 배열에 없습니다.`);
    },
  };

  if ((key === "linear" || key === "binary") && target === null) throw new Error("탐색 알고리즘에는 찾을 값이 필요합니다");
  algorithms[key]();
  return steps;
}

// ---------- 실험 Agent의 완료 조건 ----------

const METRICS = { compare: "비교 횟수", write: "쓰기 횟수" };

/** 계획이 올바른지 검사하고, 고칠 것이 없으면 정리한 계획을 돌려준다. info는 { key: {name, kind} }. */
function checkPlan(plan, info) {
  const isInt = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;
  const stop = (why) => { throw new Error(why); };
  if (typeof plan?.possible !== "boolean" || typeof plan.reason !== "string") stop("형식이 다릅니다");
  if (!Array.isArray(plan.steps) || !isInt(plan.steps.length, 1, 5) || !plan.steps.every((s) => typeof s === "string")) stop("순서가 없습니다");
  if (!Object.hasOwn(info, plan.algorithm) || !(plan.rival === "none" || Object.hasOwn(info, plan.rival))) stop("없는 알고리즘입니다");
  if (!Object.hasOwn(METRICS, plan.metric)) stop("없는 측정값입니다");
  if (!["fewer_than_rival", "more_than_rival", "at_most", "at_least"].includes(plan.relation)) stop("없는 관계입니다");
  if (!isInt(plan.amount, 0, 500) || !isInt(plan.min_length, 2, 16) || !isInt(plan.max_length, 2, 16)) stop("숫자 범위가 다릅니다");
  if (!plan.possible) return plan;
  const { kind } = info[plan.algorithm];
  if (plan.min_length > plan.max_length) stop("배열 길이 범위가 거꾸로입니다");
  if (kind === "search" && plan.metric === "write") stop("탐색은 쓰기를 하지 않습니다");
  if (!plan.relation.endsWith("rival")) return { ...plan, rival: "none" };
  if (plan.rival === "none" || plan.rival === plan.algorithm || info[plan.rival].kind !== kind) stop("같은 종류의 다른 알고리즘과 견주어야 합니다");
  if (plan.amount < 1) stop("차이는 1 이상이어야 합니다");
  return plan;
}

function conditionText(plan, info) {
  const length = plan.min_length === plan.max_length ? `숫자 ${plan.min_length}개` : `숫자 ${plan.min_length}~${plan.max_length}개`;
  const start = `${length} 배열에서 ${info[plan.algorithm].name}의 ${METRICS[plan.metric]}가`;
  if (plan.rival !== "none") {
    return `${start} ${info[plan.rival].name}보다 ${plan.amount}번 이상 ${plan.relation === "fewer_than_rival" ? "적다" : "많다"}`;
  }
  return `${start} ${plan.amount}번 ${plan.relation === "at_most" ? "이하" : "이상"}이다`;
}

const measure = (key, numbers, target) => runSteps(key, numbers, target).at(-1).counts;

function verifyPlan(plan, numbers, target, info) {
  const keys = plan.rival === "none" ? [plan.algorithm] : [plan.algorithm, plan.rival];
  const [mine, other] = keys.map((key) => measure(key, numbers, target)[plan.metric]);
  const ok = {
    fewer_than_rival: other - mine >= plan.amount, more_than_rival: mine - other >= plan.amount,
    at_most: mine <= plan.amount, at_least: mine >= plan.amount,
  }[plan.relation];
  const lengthOk = plan.min_length <= numbers.length && numbers.length <= plan.max_length;
  return {
    ok: ok && lengthOk, length_ok: lengthOk, metric: METRICS[plan.metric],
    counts: keys.map((key, i) => ({ algorithm: key, name: info[key].name, value: [mine, other][i] })),
  };
}
