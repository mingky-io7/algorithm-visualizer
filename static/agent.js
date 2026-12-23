// 실험 Agent 화면: 문제 → 계획 승인 → Agent 작업 → 결과 검증. 도구와 검증은 모두 서버(agent.py)에 있다.
{
  const STORE = "algorithm-steps-experiments";
  const TOOL_NAMES = {
    make_array: "배열 만들기", run_algorithm: "알고리즘 실행", compare_algorithms: "알고리즘 비교",
    search_arrays: "여러 배열 시험", survey: "평균 재기", submit_answer: "답 제출", submit_winner: "1등 제출",
  };
  const PATTERN_NAMES = {
    random: "무작위", sorted: "정렬된", reversed: "역순", nearly_sorted: "거의 정렬된",
    small_last: "가장 작은 값이 맨 뒤인", few_values: "같은 값이 많은", same: "모두 같은 값인",
  };
  const CHECKER = window.standalone ? "프로그램" : "서버"; // 답을 다시 실행해 검증하는 쪽
  const name = (key) => byKey(key)?.name ?? key;
  let goal = "";
  let plan = null; // 승인을 기다리는 계획
  let abort = null; // 진행 중인 요청을 멈추는 단추용

  // ---------- 그리기 도우미 ----------

  function button(label, onClick, main = false) {
    const b = el("button", main ? "main" : "", label);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }

  function buttons(...items) {
    const row = el("div", "buttons");
    row.append(...items);
    return row;
  }

  function list(tag, items) {
    const node = el(tag);
    node.append(...items.map((text) => el("li", "", text)));
    return node;
  }

  function setStep(n) {
    [...$("agent-steps").children].forEach((li, i) => {
      li.className = i === n ? "now" : i < n ? "past" : "";
      if (i === n) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
    });
  }

  function clear() {
    for (const id of ["plan", "agent-log", "agent-result"]) $(id).replaceChildren();
    $("agent-status").textContent = "";
  }

  function fail(message) {
    $("agent-status").textContent = "";
    $("agent-result").replaceChildren(el("p", "card error", message));
  }

  const inputText = (r) => `[${r.numbers.join(", ")}]${r.target ? `에서 ${r.target} 찾기` : ""}`;
  const countsText = (counts) => Object.entries(counts)
    .map(([key, c]) => `${name(key)} 비교 ${c.compare}번, 쓰기 ${c.write}번`).join(" / ");

  // ---------- 1. 문제 → 2. 계획 ----------

  async function makePlan(feedback) {
    if (abort) return;
    const old = plan;
    plan = null;
    clear();
    setStep(1);
    $("agent-status").textContent = "계획을 세우는 중…";
    abort = new AbortController();
    try {
      const res = await post("/api/agent/plan", { goal, feedback, plan_id: feedback ? old?.plan_id : null }, abort.signal);
      const answer = await res.json();
      if (!answer.possible) {
        setStep(0);
        fail(`이 목표는 실험할 수 없습니다. ${answer.reason}`);
        return;
      }
      plan = answer;
      showPlan();
    } catch (e) {
      setStep(0);
      fail(e.message);
    } finally {
      abort = null;
    }
  }

  function showPlan() {
    $("agent-status").textContent = "아직 아무것도 실행하지 않았습니다. 계획을 보고 결정해 주세요.";
    const card = el("div", "card");
    const dl = el("dl");
    const add = (label, node, className = "") => {
      const dd = el("dd", className);
      dd.append(node);
      dl.append(el("dt", "", label), dd);
    };
    add("목표", goal, "goal");
    add("완료 조건", plan.condition, "goal");
    add("순서", list("ol", plan.steps));
    add("쓸 도구", list("ul", Object.entries(plan.tools).map(([key, text]) => `${TOOL_NAMES[key]}: ${text}`)));
    add("한도", `AI를 최대 ${plan.max_turns}번 부릅니다. 그 안에 못 찾으면 멈춥니다.`);

    const edit = el("form");
    const label = el("label", "grow", "고칠 점이 있으면 적어 주세요");
    const input = el("input");
    input.id = "plan-feedback";
    input.maxLength = 300;
    input.required = true;
    input.autocomplete = "off";
    input.placeholder = "예: 숫자를 10개로, 차이는 5번 이상으로";
    label.append(input);
    const send = el("button", "", "고쳐서 다시 계획");
    edit.append(label, send);
    edit.addEventListener("submit", (e) => { e.preventDefault(); makePlan(input.value.trim()); });

    card.append(el("h2", "", "이 계획대로 실험할까요?"), dl,
      buttons(button("승인하고 시작", approve, true), button("거절", reject)), edit);
    $("plan").replaceChildren(card);
  }

  function reject() {
    plan = null;
    clear();
    setStep(0);
    $("agent-status").textContent = "계획을 거절했습니다. 아무것도 실행하지 않았습니다.";
  }

  // ---------- 3. 작업 ----------

  /** 도구의 입력과 결과를 화면에 보여 줄 줄 목록으로 바꾼다. */
  function toolLines(tool, input, output) {
    if (tool === "make_array") return [`결과: ${inputText(output)}`];
    if (tool === "run_algorithm") return [`입력: ${inputText(input)}`, `결과: ${countsText({ [input.algorithm]: output })}`];
    if (tool === "compare_algorithms") return [`입력: ${inputText(input)}`, `결과: ${countsText(output)}`];
    const arrays = (count) => `${PATTERN_NAMES[input.pattern]} 배열(숫자 ${input.length}개) ${count}개`;
    if (tool === "survey") return [`입력: ${arrays(input.count)}`, `평균: ${countsText(output.averages)}`];
    return [`입력: ${arrays(`최대 ${input.tries}`)}`, `${output.satisfied ? "조건을 만족하는 배열" : "조건에 가장 가까운 배열"}: ${inputText(output)}`, ...output.lines];
  }

  function logEvent(event) {
    const li = el("li");
    if (event.type === "tool") {
      const input = event.input;
      li.append(el("b", "", TOOL_NAMES[event.name] ?? event.name));
      if (input.why) li.append(el("span", "", input.why));
      if (event.output.error) {
        li.className = "fail";
        li.append(el("span", "", event.output.error));
      } else {
        li.append(...toolLines(event.name, input, event.output).map((text) => el("span", "", text)));
      }
    } else {
      li.className = event.ok ? "pass" : "fail";
      li.append(el("b", "", `${CHECKER} 검증 ${event.ok ? "통과" : "실패"}`),
        el("span", "", `제출: ${event.answer ?? inputText(event)}`),
        ...event.lines.map((line) => el("span", "", `${line.ok ? "통과" : "실패"} - ${line.text}`)));
    }
    $("agent-log").append(li);
    li.scrollIntoView({ block: "nearest" });
  }

  async function approve() {
    if (abort || !plan) return;
    const approved = plan;
    plan = null;
    setStep(2);
    $("plan").replaceChildren(el("p", "card", `승인한 완료 조건: ${approved.condition}`));
    $("agent-status").textContent = "Agent가 실험하고 있습니다…";
    abort = new AbortController();
    const { signal } = abort;
    $("agent-result").replaceChildren(buttons(button("멈추기", () => abort?.abort())));
    let done = null;
    try {
      const res = await post("/api/agent/run", { plan_id: approved.plan_id }, signal);
      await readEvents(res, (event) => {
        if (event.type === "done") done = event;
        else logEvent(event);
      });
      if (!done) throw new Error("작업이 중간에 끊겼습니다. 다시 시도해 주세요.");
      finish(approved, done);
    } catch (e) {
      fail(signal.aborted ? "사용자가 작업을 멈췄습니다." : e.message);
    } finally {
      abort = null;
    }
  }

  // ---------- 4. 결과 검증과 저장 승인 ----------

  function finish(approved, done) {
    setStep(3);
    $("agent-status").textContent = "";
    if (!done.ok) return fail(`목표를 이루지 못했습니다. ${done.text}`);
    game.sound("finish");
    game.confetti();
    const record = {
      goal, condition: approved.condition, algorithm: done.play.algorithm, rival: done.play.rival, answer: done.answer,
      numbers: done.numbers, target: done.target, counts: done.lines.map((line) => line.text).join(" / "), text: done.text,
    };
    const card = el("div", "card");
    const dl = el("dl");
    const found = done.answer ? [["찾은 1등", done.answer], ["볼 예시 배열", inputText(record)]] : [["찾은 배열", inputText(record)]];
    for (const [label, text] of [...found, ["완료 조건", record.condition],
      [`${CHECKER === "서버" ? "서버가" : "프로그램이"} 잰 결과`, record.counts]]) {
      dl.append(el("dt", "", label), el("dd", "", text));
    }
    const note = el("div", "explain");
    note.append(el("b", "", "왜 그럴까요? Agent의 설명"), inline(el("span"), record.text));
    const actions = buttons(
      button("승인하고 기록에 저장", () => { save(record); actions.replaceChildren(playButton(record), el("span", "", "기록에 저장했습니다.")); }, true),
      playButton(record),
      button("저장하지 않기", () => actions.replaceChildren(playButton(record), el("span", "", "저장하지 않았습니다."))),
    );
    card.append(el("h2", "", "목표를 이뤘습니다. 이 결과를 저장할까요?"), dl, note,
      el("p", "", "횟수는 알고리즘을 직접 실행해 잰 값이고, 설명은 AI가 쓴 글이라 틀릴 수 있습니다."), actions);
    $("agent-result").replaceChildren(card);
  }

  const playButton = (record) => button("블록으로 직접 보기", () => play(record));

  function play(record) {
    $("numbers").value = record.numbers.join(", ");
    if (record.target) $("target").value = record.target;
    const compare = record.rival !== "none";
    setMode(compare ? "compare" : "watch");
    select(record.algorithm);
    if (compare) {
      $("rival").value = record.rival;
      load();
    }
    scrollTo(0, 0);
  }

  // ---------- 저장한 기록 ----------

  function valid(r) {
    return r && typeof r.goal === "string" && typeof r.condition === "string" && typeof r.counts === "string"
      && byKey(r.algorithm) && (r.rival === "none" || byKey(r.rival)?.kind === byKey(r.algorithm).kind)
      && Array.isArray(r.numbers) && r.numbers.every(Number.isInteger);
  }

  let records = [];

  function store() {
    try {
      localStorage.setItem(STORE, JSON.stringify(records));
    } catch {
      // 저장이 막힌 브라우저에서는 이번 방문 동안만 보여 준다
    }
    showRecords();
  }

  function save(record) {
    records = [record, ...records].slice(0, 20);
    store();
  }

  function showRecords() {
    if (!records.length) return $("records").replaceChildren();
    const card = el("div", "card");
    card.append(el("h2", "", "승인한 실험 기록"), ...records.map((r) => {
      const row = el("div", "record");
      row.append(el("b", "", r.goal), el("span", "", r.condition), el("span", "", `${typeof r.answer === "string" ? r.answer : inputText(r)} → ${r.counts}`),
        buttons(playButton(r), button("지우기", () => { records = records.filter((x) => x !== r); store(); })));
      return row;
    }));
    $("records").replaceChildren(card);
  }

  // app.js가 알고리즘 목록을 받은 뒤 부른다
  window.startAgent = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(STORE));
      records = Array.isArray(saved) ? saved.filter(valid) : [];
    } catch {
      records = [];
    }
    showRecords();
  };

  setStep(0);
  $("goal-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (abort) return;
    goal = $("goal").value.trim();
    if (goal) makePlan();
  });
  for (const b of $("goal-examples").children) {
    b.addEventListener("click", () => { $("goal").value = b.textContent; $("goal").focus(); });
  }
}
