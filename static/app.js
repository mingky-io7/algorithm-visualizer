const $ = (id) => document.getElementById(id);
const ROLE = { compare: "비교", swap: "이동", pivot: "기준", found: "찾음" };

let algorithms = [];
let current = null; // 선택한 알고리즘
let input = null; // 지금 단계들을 만든 입력값 { algorithm, numbers, target }
let steps = [];
let index = 0;
let timer = null;
let history = [];
let runId = 0;

async function post(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`서버가 요청을 처리하지 못했습니다(${res.status}).`);
  return res;
}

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
    const data = await (await post("/api/run", next)).json();
    if (id !== runId) return; // 그사이 다른 알고리즘을 골랐다면 버린다
    input = next;
    steps = data.steps;
    $("seek").max = steps.length - 1;
    show(0);
  } catch (e) {
    if (id === runId) $("form-error").textContent = e.message;
  }
}

function select(key) {
  current = algorithms.find((a) => a.key === key);
  steps = []; // 새 단계가 올 때까지 이전 단계로 조작하지 못하게 한다
  for (const b of $("tabs").children) b.setAttribute("aria-pressed", b.dataset.key === key);
  $("target-field").hidden = current.kind !== "search";
  $("name").textContent = current.name;
  $("summary").textContent = current.summary;
  $("code").replaceChildren(...current.code.split("\n").map((line) => {
    const span = document.createElement("span");
    span.textContent = line;
    return span;
  }));
  const c = current.complexity;
  const rows = [["최선", c.best], ["평균", c.average], ["최악", c.worst], ["추가 메모리", c.space]];
  $("complexity").replaceChildren(...rows.flatMap(([k, v]) => {
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = k;
    dd.textContent = v;
    return [dt, dd];
  }));
  load();
}

// ---------- 그리기와 재생 ----------

function show(i) {
  if (!steps.length) return;
  index = Math.max(0, Math.min(i, steps.length - 1));
  const s = steps[index];
  const box = $("bars");
  if (box.children.length !== s.array.length) {
    box.replaceChildren(...s.array.map(() => {
      const bar = document.createElement("div");
      bar.append(document.createElement("span"), document.createElement("i"), document.createElement("small"));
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
  $("message").textContent = s.message;
  $("count").textContent = `${index + 1} / ${steps.length}단계`;
  $("seek").value = index;
  [...$("code").children].forEach((el, k) => el.classList.toggle("now", k === s.line - 1));
  $("first").disabled = $("prev").disabled = index === 0;
  $("next").disabled = index === steps.length - 1;
}

function stop() {
  clearTimeout(timer);
  timer = null;
  $("play").textContent = "재생";
}

function tick() {
  timer = setTimeout(() => {
    show(index + 1);
    if (index === steps.length - 1) stop();
    else tick();
  }, 1650 - $("speed").value * 150);
}

function toggle() {
  if (timer) return stop();
  if (index === steps.length - 1) show(0);
  $("play").textContent = "멈춤";
  tick();
}

function move(i) {
  stop();
  show(i);
}

// ---------- AI 도우미 ----------

function bubble(kind, text) {
  const p = document.createElement("p");
  p.className = kind;
  p.textContent = text;
  $("log").append(p);
  $("log").scrollTop = $("log").scrollHeight;
  return p;
}

function setBusy(busy) {
  for (const b of document.querySelectorAll(".chat button")) b.disabled = busy;
}

async function ask(question) {
  if (!steps.length) return;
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

// ---------- 시작 ----------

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
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.key = a.key;
    b.textContent = a.name;
    b.addEventListener("click", () => select(a.key));
    return b;
  }));
  select("bubble");
})();
