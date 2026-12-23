const $ = (id) => document.getElementById(id);
const ROLE = { compare: "비교", swap: "이동", pivot: "기준", found: "찾음" };

const panels = [...document.querySelectorAll(".panel")].map((root) => ({
  root,
  bars: root.querySelector(".bars"),
  counts: root.querySelector(".counts"),
  message: root.querySelector(".message"),
  steps: [],
}));

let algorithms = [];
let current = null; // 선택한 알고리즘
let comparing = false;
let input = null; // 지금 단계들을 만든 입력값 { algorithm, numbers, target }
let total = 0; // 두 화면 중 더 긴 쪽의 단계 수. 불러오는 중이면 0
let index = 0;
let timer = null;
let history = [];
let runId = 0;

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

async function post(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : `서버가 요청을 처리하지 못했습니다(${res.status}).`);
  }
  return res;
}

const byKey = (key) => algorithms.find((a) => a.key === key);
const rival = () => byKey($("rival").value);

// ---------- 입력 ----------

function readInput() {
  const parts = $("numbers").value.split(/[\s,]+/).filter(Boolean);
  const valid = (text) => /^\d+$/.test(text) && +text >= 1 && +text <= 99;
  if (parts.length < 2 || parts.length > 16) throw new Error("숫자를 2개에서 16개까지 적어 주세요.");
  const wrong = parts.find((p) => !valid(p));
  if (wrong) throw new Error(`1부터 99까지의 정수만 쓸 수 있습니다: ${wrong}`);
  const search = current.kind === "search";
  if (search && !valid($("target").value)) throw new Error("찾을 값을 1부터 99 사이로 적어 주세요.");
  return {
    algorithm: current.key,
    numbers: parts.map(Number),
    target: search ? Number($("target").value) : null,
  };
}

async function load() {
  stop();
  const id = ++runId;
  $("form-error").textContent = "";
  try {
    const next = readInput();
    const keys = comparing ? [current.key, rival().key] : [current.key];
    const results = await Promise.all(keys.map(async (algorithm) =>
      (await (await post("/api/run", { ...next, algorithm })).json()).steps));
    if (id !== runId) return; // 그사이 다른 알고리즘을 골랐다면 버린다
    input = next;
    panels.forEach((p, i) => { p.steps = results[i] || []; });
    total = Math.max(...results.map((s) => s.length));
    $("seek").max = total - 1;
    show(0);
  } catch (e) {
    if (id === runId) $("form-error").textContent = e.message;
  }
}

function select(key) {
  const kindChanged = current?.kind !== byKey(key).kind;
  current = byKey(key);
  total = 0; // 새 단계가 올 때까지 이전 단계로 조작하지 못하게 한다
  for (const b of $("tabs").children) b.setAttribute("aria-pressed", b.dataset.key === key);
  $("target-field").hidden = current.kind !== "search";
  $("main").dataset.kind = current.kind;

  // 상대는 같은 종류 중에서만 고른다. 고를 수 있으면 이전 선택을 유지한다
  const others = algorithms.filter((a) => a.kind === current.kind && a.key !== key);
  const before = $("rival").value;
  $("rival").replaceChildren(...others.map((a) => new Option(a.name, a.key)));
  if (others.some((a) => a.key === before)) $("rival").value = before;
  else if (kindChanged && others.some((a) => a.key === "quick")) $("rival").value = "quick";

  $("name").textContent = current.name;
  panels[0].root.querySelector(".panel-name").textContent = current.name;
  $("summary").textContent = current.summary;
  $("code").replaceChildren(...current.code.split("\n").map((line) => el("span", "", line)));
  const c = current.complexity;
  const rows = [["최선", c.best], ["평균", c.average], ["최악", c.worst], ["추가 메모리", c.space]];
  $("complexity").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", "", k), el("dd", "", v)]));
  resetQuiz();
  load();
}

function setComparing(on) {
  comparing = on;
  total = 0;
  $("compare").setAttribute("aria-pressed", on);
  $("compare").textContent = on ? "비교 끝내기" : "비교하기";
  $("main").classList.toggle("comparing", on);
  panels[1].root.hidden = !on;
  panels[0].root.querySelector(".panel-name").hidden = !on;
  for (const s of document.querySelectorAll(".single")) s.hidden = on;
  $("result").hidden = true;
  load();
}

// ---------- 그리기와 재생 ----------

function draw(panel, s) {
  const box = panel.bars;
  if (box.children.length !== s.array.length) {
    box.replaceChildren(...s.array.map(() => {
      const bar = el("div");
      bar.append(el("span"), el("i"), el("small"));
      return bar;
    }));
  }
  s.array.forEach((value, k) => {
    const bar = box.children[k];
    const role = s.marks[k];
    const done = s.done.includes(k);
    const out = s.active && (k < s.active[0] || k > s.active[1]) && !done;
    bar.className = `bar ${role || (done ? "done" : "")} ${out ? "out" : ""}`;
    bar.children[0].textContent = value;
    bar.children[1].style.height = `calc((100% - 50px) * ${value / 99})`;
    bar.children[2].textContent = ROLE[role] || (done ? "확정" : k);
  });
  box.setAttribute("aria-label", `배열: ${s.array.join(", ")}`);
  panel.message.textContent = s.message;
  panel.counts.textContent = `비교 ${s.counts.compare}번`
    + (current.kind === "sort" ? ` · 쓰기 ${s.counts.write}번` : "");
}

function show(i) {
  if (!total) return;
  index = Math.max(0, Math.min(i, total - 1));
  for (const p of panels) {
    // 먼저 끝난 쪽은 마지막 단계에서 기다린다
    if (p.steps.length) draw(p, p.steps[Math.min(index, p.steps.length - 1)]);
  }
  $("count").textContent = `${index + 1} / ${total}단계`;
  $("seek").value = index;
  const { line } = panels[0].steps[Math.min(index, panels[0].steps.length - 1)];
  [...$("code").children].forEach((node, k) => node.classList.toggle("now", k === line - 1));
  $("first").disabled = $("prev").disabled = index === 0;
  $("next").disabled = index === total - 1;
  showResult();
}

function showResult() {
  const finished = comparing && index === total - 1;
  $("result").hidden = !finished;
  if (!finished) return;
  const names = [current.name, rival().name];
  const last = panels.map((p) => p.steps.at(-1).counts);
  const kinds = [["compare", "비교 횟수"]];
  if (current.kind === "sort") kinds.push(["write", "쓰기 횟수"]);
  $("result").replaceChildren(
    el("h2", "", "결과"),
    ...kinds.map(([key, label]) => {
      const values = last.map((c) => c[key]);
      const max = Math.max(...values, 1);
      const group = el("div", "race");
      const winner = values[0] === values[1] ? "두 알고리즘이 같습니다"
        : `${names[values[0] < values[1] ? 0 : 1]} 쪽이 ${Math.abs(values[0] - values[1])}번 적습니다`;
      group.append(el("h3", "", `${label}: ${winner}`), ...values.map((value, k) => {
        const row = el("div", "race-row");
        const track = el("div", "track");
        const bar = el("i");
        bar.style.width = `${(value / max) * 100}%`;
        track.append(bar);
        row.append(el("span", "", names[k]), track, el("b", "", value));
        return row;
      }));
      return group;
    }),
    el("p", "", current.kind === "sort"
      ? "자리 바꾸기 한 번은 쓰기 2번이고, 같은 자리끼리 바꾸는 경우도 코드대로 셉니다. 처음 배열의 순서와 길이에 따라 결과가 달라지니 숫자를 바꿔 다시 겨뤄 보세요."
      : "이진 탐색은 정렬된 배열에서만 쓸 수 있습니다. 미리 정렬하는 데 드는 횟수는 여기에 넣지 않았습니다."),
  );
}

function stop() {
  clearTimeout(timer);
  timer = null;
  $("play").textContent = "재생";
}

function tick() {
  timer = setTimeout(() => {
    show(index + 1);
    if (index === total - 1) stop();
    else tick();
  }, 1650 - $("speed").value * 150);
}

function toggle() {
  if (timer) return stop();
  if (!total) return;
  if (index === total - 1) show(0);
  $("play").textContent = "멈춤";
  tick();
}

function move(i) {
  stop();
  show(i);
}

// ---------- AI 도우미 ----------

function bubble(kind, text) {
  const p = el("p", kind, text);
  $("log").append(p);
  $("log").scrollTop = $("log").scrollHeight;
  return p;
}

function setBusy(busy) {
  for (const b of document.querySelectorAll(".chat button")) b.disabled = busy;
}

async function ask(question) {
  if (!total) return;
  stop();
  setBusy(true);
  bubble("user", question);
  const reply = bubble("assistant", "생각하는 중…");
  let answer = "";
  try {
    const res = await post("/api/chat", { ...input, step: index, question, history });
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.error) throw new Error(event.error);
        answer += event.text;
        reply.textContent = answer;
        $("log").scrollTop = $("log").scrollHeight;
      }
    }
    if (!answer) throw new Error("답변을 받지 못했습니다. 다시 물어봐 주세요.");
    history = [...history, { role: "user", content: question }, { role: "assistant", content: answer.slice(0, 8000) }].slice(-20);
  } catch (e) {
    if (!answer) reply.remove();
    bubble("error", e.message);
  } finally {
    setBusy(false);
  }
}

// ---------- AI 퀴즈 ----------

let quizId = 0;
let asked = [];
let score = { right: 0, solved: 0 };

function resetQuiz() {
  quizId++; // 오고 있던 문제는 버린다
  asked = [];
  score = { right: 0, solved: 0 };
  $("quiz").replaceChildren();
  $("quiz-status").textContent = `${current.name} 문제를 냅니다. AI가 만든 문제라 틀릴 수 있습니다.`;
  $("quiz-next").textContent = "문제 받기";
  $("quiz-next").disabled = false;
}

async function nextQuiz() {
  const id = ++quizId;
  $("quiz-next").disabled = true;
  $("quiz").replaceChildren(el("p", "", "문제를 만드는 중…"));
  try {
    const quiz = await (await post("/api/quiz", { algorithm: current.key, asked })).json();
    if (id !== quizId) return;
    asked = [...asked, quiz.question.slice(0, 500)].slice(-5);
    showQuiz(quiz);
  } catch (e) {
    if (id !== quizId) return;
    $("quiz").replaceChildren(el("p", "error", e.message));
    $("quiz-next").disabled = false;
  }
}

function showQuiz(quiz) {
  const buttons = quiz.choices.map((choice, k) => {
    const b = el("button", "", choice);
    b.type = "button";
    b.addEventListener("click", () => {
      const right = k === quiz.answer;
      score.solved++;
      if (right) score.right++;
      buttons.forEach((other, n) => {
        other.disabled = true;
        if (n === quiz.answer) { other.classList.add("right"); other.textContent += " (정답)"; }
        else if (n === k) { other.classList.add("wrong"); other.textContent += " (내 답)"; }
      });
      $("quiz").append(el("p", "explain", `${right ? "맞았습니다." : "아쉽지만 틀렸습니다."} ${quiz.explanation}`));
      $("quiz-status").textContent = `${score.solved}문제 중 ${score.right}문제를 맞혔습니다.`;
      $("quiz-next").disabled = false;
      $("quiz-next").focus();
    });
    return b;
  });
  $("quiz-next").textContent = "다음 문제";
  $("quiz").replaceChildren(el("p", "ask", quiz.question), ...buttons);
}

// ---------- 시작 ----------

$("compare").addEventListener("click", () => setComparing(!comparing));
$("rival").addEventListener("change", () => { total = 0; load(); });
$("quiz-next").addEventListener("click", nextQuiz);
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.target.closest("input, select")) return;
  if (e.key === "ArrowLeft") move(index - 1);
  else if (e.key === "ArrowRight") move(index + 1);
  else if (e.key === " " && !e.target.closest("button")) toggle();
  else return;
  e.preventDefault();
});
$("inputs").addEventListener("submit", (e) => { e.preventDefault(); load(); });
$("random").addEventListener("click", () => {
  const numbers = Array.from({ length: 10 }, () => 1 + Math.floor(Math.random() * 99));
  $("numbers").value = numbers.join(", ");
  $("target").value = numbers[Math.floor(Math.random() * numbers.length)];
  load();
});
$("first").addEventListener("click", () => move(0));
$("prev").addEventListener("click", () => move(index - 1));
$("next").addEventListener("click", () => move(index + 1));
$("play").addEventListener("click", toggle);
$("seek").addEventListener("input", (e) => move(Number(e.target.value)));
$("ask").addEventListener("submit", (e) => {
  e.preventDefault();
  const question = $("question").value.trim();
  if (!question) return;
  $("question").value = "";
  ask(question);
});
for (const b of $("suggest").children) b.addEventListener("click", () => ask(b.textContent));

(async () => {
  try {
    algorithms = await (await fetch("/api/algorithms")).json();
  } catch {
    $("form-error").textContent = "서버에 연결하지 못했습니다. 서버를 켠 뒤 새로고침해 주세요.";
    return;
  }
  $("tabs").replaceChildren(...algorithms.map((a) => {
    const b = el("button", "", a.name);
    b.type = "button";
    b.dataset.key = a.key;
    b.addEventListener("click", () => select(a.key));
    return b;
  }));
  select("bubble");
})();
