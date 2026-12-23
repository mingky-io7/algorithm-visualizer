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
let mode = "watch"; // watch(구경), challenge(도전), compare(비교), agent(실험 Agent)
let input = null; // 지금 단계들을 만든 입력값 { algorithm, numbers, target }
let total = 0; // 두 화면 중 더 긴 쪽의 단계 수. 불러오는 중이면 0
let index = 0;
let timer = null;
let fromStart = false; // 건너뛰지 않고 처음부터 재생했는지
let history = [];
let runId = 0;

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

async function post(url, body, signal) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : `서버가 요청을 처리하지 못했습니다(${res.status}).`);
  }
  return res;
}

/** 한 줄에 JSON 하나씩 오는 응답을 읽어 onEvent에 넘긴다. */
async function readEvents(res, onEvent) {
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      const event = JSON.parse(line);
      if (event.error) throw new Error(event.error);
      onEvent(event);
    }
  }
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
  fromStart = false;
  clearChallenge();
  const id = ++runId;
  $("form-error").textContent = "";
  try {
    const next = readInput();
    const keys = mode === "compare" ? [current.key, rival().key] : [current.key];
    const results = await Promise.all(keys.map(async (algorithm) =>
      (await (await post("/api/run", { ...next, algorithm })).json()).steps));
    if (id !== runId) return; // 그사이 다른 알고리즘을 골랐다면 버린다
    input = next;
    panels.forEach((p, i) => { p.steps = results[i] || []; });
    total = Math.max(...results.map((s) => s.length));
    $("seek").max = total - 1;
    show(0);
    if (mode === "challenge") startChallenge();
    if (mode === "compare") await showVersus();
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

function setMode(next) {
  mode = next;
  total = 0;
  $("main").dataset.mode = mode;
  for (const b of $("modes").children) b.setAttribute("aria-pressed", b.dataset.mode === mode);
  $("result").hidden = true;
  $("tabs").hidden = mode === "agent";
  if (mode !== "agent") return load();
  stop();
  clearChallenge();
  runId++; // 오고 있던 단계는 버린다
}

// ---------- 그리기와 재생 ----------

const pace = () => 1650 - $("speed").value * 150; // 한 단계에 머무는 시간(ms)

function makeBar() {
  const bar = el("div");
  const block = el("div", "block");
  block.append(el("span"));
  bar.append(block, el("small"));
  return bar;
}

/** 두 블록이 서로를 뛰어넘어 자리를 바꾼다. 화면 순서는 바로 바뀌고, 움직임만 나중에 따라온다. */
function swapBars(box, i, j, duration) {
  const [a, b] = [box.children[i], box.children[j]];
  const gap = b.offsetLeft - a.offsetLeft;
  const mark = document.createComment("");
  a.replaceWith(mark);
  b.replaceWith(a);
  mark.replaceWith(b);
  if (!duration) return;
  const hop = (node, from, height) => node.firstChild.animate([
    { transform: `translate(${from}px, 0)` },
    { transform: `translate(${from / 2}px, ${height}px)` },
    { transform: "translate(0, 0)" },
  ], { duration, easing: "ease-in-out" });
  hop(a, -gap, -70);
  hop(b, gap, -25);
}

function draw(panel, s, duration) {
  const box = panel.bars;
  // 빠르게 넘기면 남은 움직임을 끝내고 제자리에서 다시 시작한다
  for (const bar of box.children) for (const move of bar.getAnimations({ subtree: true })) move.cancel();
  if (box.children.length !== s.array.length) {
    box.replaceChildren(...s.array.map(makeBar));
    panel.shown = null;
    box.classList.toggle("many", s.array.length > 10);
  }
  const changed = panel.shown ? s.array.flatMap((v, k) => (v === panel.shown[k] ? [] : [k])) : [];
  const [i, j] = changed;
  if (changed.length === 2 && s.array[i] === panel.shown[j] && s.array[j] === panel.shown[i]) {
    swapBars(box, i, j, duration);
  } else if (duration) {
    for (const k of changed) {
      box.children[k].firstChild.animate([
        { transform: "translateY(-120px)", opacity: 0 },
        { transform: "translateY(0)", opacity: 1 },
      ], { duration: duration * 0.7, easing: "ease-in" });
    }
  }
  panel.shown = s.array;

  s.array.forEach((value, k) => {
    const bar = box.children[k];
    const role = s.marks[k];
    const done = s.done.includes(k);
    const out = s.active && (k < s.active[0] || k > s.active[1]) && !done;
    bar.className = `bar ${role || (done ? "done" : "")} ${out ? "out" : ""} ${value < 16 ? "low" : ""}`;
    const block = bar.firstChild;
    block.style.height = `calc((100% - 74px) * ${value / 99} + 6px)`;
    block.firstChild.textContent = value;
    bar.lastChild.textContent = ROLE[role] || (done ? "확정" : k);
  });
  box.setAttribute("aria-label", `배열: ${s.array.join(", ")}`);
  panel.message.textContent = s.message;
  panel.counts.textContent = `비교 ${s.counts.compare}번`
    + (current.kind === "sort" ? ` · 쓰기 ${s.counts.write}번` : "");
}

function show(i) {
  if (!total) return;
  const before = index;
  index = Math.max(0, Math.min(i, total - 1));
  // 한 단계씩 움직일 때만 블록이 뛴다
  const oneStep = Math.abs(index - before) === 1 && !game.calm.matches;
  const duration = oneStep ? Math.min(450, (mode === "challenge" ? CHALLENGE_PACE : pace()) * 0.8) : 0;
  for (const p of panels) {
    // 먼저 끝난 쪽은 마지막 단계에서 기다린다
    if (p.steps.length) draw(p, p.steps[Math.min(index, p.steps.length - 1)], duration);
  }
  $("count").textContent = `${index + 1} / ${total}단계`;
  $("seek").value = index;
  const now = panels[0].steps[Math.min(index, panels[0].steps.length - 1)];
  // 도전 중에는 코드 강조가 답을 알려 주므로 끈다
  [...$("code").children].forEach((node, k) => node.classList.toggle("now", mode !== "challenge" && k === now.line - 1));
  $("first").disabled = $("prev").disabled = index === 0;
  $("next").disabled = index === total - 1;
  if (index === before + 1) {
    const roles = Object.values(now.marks);
    if (index === total - 1) game.sound("finish");
    else if (roles.includes("swap")) game.sound("move");
    else if (roles.includes("compare")) game.sound("compare");
  }
  showResult();
}

function showResult() {
  const finished = mode === "compare" && index === total - 1;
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

// ---------- 차이점과 장단점 ----------

const SORTED = [12, 23, 38, 45, 54, 66, 71, 90];
const SITUATIONS = {
  sort: [["이미 정렬된 배열", SORTED], ["뒤섞인 배열", [38, 12, 71, 23, 54, 90, 45, 66]], ["역순 배열", [...SORTED].reverse()]],
  search: [["맨 앞 값 찾기", SORTED, 12], ["맨 뒤 값 찾기", SORTED, 90], ["없는 값 찾기", SORTED, 50]],
};

function table(title, names, rows) {
  const node = el("table");
  const line = (tag, cells) => {
    const tr = el("tr");
    tr.append(...cells.map((text, i) => {
      const cell = el(i ? tag : "th", "", text);
      cell.scope = i ? "col" : "row";
      return cell;
    }));
    return tr;
  };
  node.append(el("caption", "", title), line("th", ["", ...names]), ...rows.map((cells) => line("td", cells)));
  return node;
}

let versusRun = 0;

/** 두 알고리즘의 설명을 보여 주고, 같은 배열로 직접 잰 횟수를 덧붙인다. */
async function showVersus() {
  const pair = [current, rival()];
  const key = pair.map((a) => a.key).join();
  if ($("versus").dataset.pair === key) return;
  $("versus").dataset.pair = key;
  const id = ++versusRun; // 재는 동안 다른 알고리즘으로 바꾸면 이 결과는 버린다
  const names = pair.map((a) => a.name);
  $("versus-title").textContent = `${names.join(", ")}의 차이`;
  $("difference").textContent = current.versus[pair[1].key];
  $("sides").replaceChildren(...pair.map((a) => {
    const side = el("article");
    const list = (className, items) => {
      const ul = el("ul", className);
      ul.append(...items.map((text) => el("li", "", text)));
      return ul;
    };
    side.append(el("h3", "", a.name), el("p", "", a.summary), el("h4", "", "장점"), list("pros", a.pros),
      el("h4", "", "단점"), list("cons", a.cons), el("h4", "", "어울리는 때"), el("p", "", a.when));
    return side;
  }));
  const row = (label, get) => [label, ...pair.map(get)];
  const facts = [
    row("최선", (a) => a.complexity.best), row("평균", (a) => a.complexity.average),
    row("최악", (a) => a.complexity.worst), row("추가 메모리", (a) => a.complexity.space),
  ];
  const sorting = current.kind === "sort";
  if (sorting) facts.push(row("같은 값의 처음 순서", (a) => (a.stable ? "유지됨" : "바뀔 수 있음")));
  $("facts").replaceChildren(table("성질 비교", names, facts));
  try {
    const rows = await Promise.all(SITUATIONS[current.kind].map(async ([label, numbers, target = null]) => [label,
      ...await Promise.all(pair.map(async (a) => {
        const { steps } = await (await post("/api/run", { algorithm: a.key, numbers, target })).json();
        const { compare, write } = steps.at(-1).counts;
        return `비교 ${compare}번${sorting ? `, 쓰기 ${write}번` : ""}`;
      }))]));
    if (id === versusRun) $("facts").append(table("숫자 8개로 직접 잰 횟수", names, rows));
  } catch (e) {
    if (id === versusRun) delete $("versus").dataset.pair; // 다음에 다시 시도한다
    throw e;
  }
}

function stop() {
  clearTimeout(timer);
  timer = null;
  $("play").textContent = "재생";
}

function tick() {
  timer = setTimeout(() => {
    show(index + 1);
    if (index < total - 1) return tick();
    stop();
    if (fromStart && mode === "watch") game.watched(current.key);
  }, pace());
}

function toggle() {
  if (timer) return stop();
  if (!total) return;
  if (index === total - 1) show(0);
  if (index === 0) fromStart = true;
  $("play").textContent = "멈춤";
  tick();
}

function move(i) {
  stop();
  fromStart = false;
  show(i);
}

// ---------- 도전 ----------

const CHALLENGE_PACE = 550;
let run = null; // 진행 중인 도전 { hearts, points, combo, waiting }

function clearChallenge() {
  run = null;
  $("prompt").textContent = "";
  $("choices").replaceChildren();
}

function startChallenge() {
  run = { hearts: 3, points: 0, combo: 0, waiting: null };
  $("prompt").textContent = "알고리즘이 다음에 할 행동을 맞혀 보세요.";
  showStatus();
  advance();
}

function showStatus() {
  $("hearts").textContent = "♥".repeat(run.hearts) + "♡".repeat(3 - run.hearts);
  $("hearts").setAttribute("aria-label", `남은 하트 ${run.hearts}개`);
  $("points").textContent = `${run.points}점`;
  $("combo").textContent = run.combo >= 2 ? `${run.combo}연속!` : "";
  const left = panels[0].steps.slice(index).filter((s) => s.ask).length;
  $("left").textContent = left ? `남은 질문 ${left}개` : "";
}

function choiceButtons(labels, onPick) {
  $("choices").replaceChildren(...labels.map((label, k) => {
    const b = el("button", "", label);
    b.type = "button";
    b.addEventListener("click", () => onPick(k));
    return b;
  }));
}

/** 질문이 있는 단계가 나올 때까지 한 단계씩 진행한다. */
function advance() {
  const { ask } = panels[0].steps[index];
  if (ask) {
    run.waiting = ask;
    $("prompt").textContent = ask.prompt;
    choiceButtons(ask.choices, answerChallenge);
    return;
  }
  if (index === total - 1) return finishChallenge();
  timer = setTimeout(() => { show(index + 1); advance(); }, CHALLENGE_PACE);
}

function goOn() {
  $("choices").replaceChildren();
  $("prompt").textContent = "";
  show(index + 1);
  showStatus();
  advance();
}

function answerChallenge(k) {
  const ask = run?.waiting;
  if (!ask || k >= ask.choices.length) return;
  run.waiting = null;
  const right = k === ask.answer;
  [...$("choices").children].forEach((b, n) => {
    b.disabled = true;
    if (n === ask.answer) b.classList.add("right");
    else if (n === k) b.classList.add("wrong");
  });
  if (right) {
    run.combo++;
    run.points += 10 + Math.min(run.combo - 1, 10);
    game.sound("right");
    game.combo(run.combo);
    showStatus();
    timer = setTimeout(goOn, CHALLENGE_PACE);
    return;
  }
  run.combo = 0;
  run.hearts--;
  game.sound("wrong");
  showStatus();
  $("prompt").textContent = `정답은 "${ask.choices[ask.answer]}"입니다. ${ask.why}`;
  if (run.hearts) {
    const next = el("button", "main", "계속");
    next.type = "button";
    next.addEventListener("click", goOn);
    $("choices").append(next);
    next.focus();
  } else {
    $("prompt").textContent += " 하트를 모두 잃었습니다.";
    endButtons();
  }
}

function endButtons() {
  choiceButtons(["다시 도전", "구경하기로 보기"], (k) => (k ? setMode("watch") : load()));
  $("choices").firstChild.classList.add("main");
}

function finishChallenge() {
  showStatus();
  $("prompt").textContent = `성공! ${"★".repeat(run.hearts)}${"☆".repeat(3 - run.hearts)} ${run.points}점을 얻었습니다.`;
  endButtons();
  game.confetti();
  game.cleared(current.key, run.points, run.hearts);
}

// ---------- AI 도우미 ----------

/** **강조**와 `코드`만 꾸미고 나머지는 글자 그대로 넣는다. 같은 말은 처음 한 번만 강조한다. */
function inline(node, text, seen = new Set()) {
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`)/)) {
    if (/^\*\*[^*]+\*\*$/.test(part)) {
      const word = part.slice(2, -2);
      node.append(seen.has(word) ? word : el("strong", "", word));
      seen.add(word);
    }
    else if (/^`[^`]+`$/.test(part)) node.append(el("code", "", part.slice(1, -1)));
    else node.append(part.replaceAll("**", "")); // 아직 덜 온 강조 기호는 숨긴다
  }
  return node;
}

/** AI의 답을 핵심 한 줄, 요점 목록, 기억하기로 나눠 그린다. 형식이 달라도 글은 빠짐없이 보여 준다. */
function renderAnswer(box, text) {
  const lines = text.split("\n").map((line) => line.trim().replace(/^#+\s*/, "")).filter(Boolean);
  const seen = new Set();
  box.replaceChildren();
  lines.forEach((line, i) => {
    const point = line.match(/^(?:[-•*]|\d+[.)])\s+(.*)/);
    if (point) {
      if (box.lastChild?.tagName !== "OL") box.append(el("ol"));
      const [, title, rest] = point[1].match(/^([^:]{1,24}):\s+(.*)/) ?? [null, "", point[1]];
      const li = el("li");
      if (title) li.append(inline(el("b"), title, seen));
      li.append(inline(el("span"), rest, seen));
      box.lastChild.append(li);
    } else if (/^\**기억하기\**\s*:/.test(line)) {
      const p = el("p", "remember");
      p.append(el("b", "", "기억하기"), inline(el("span"), line.replace(/^\**기억하기\**\s*:\**\s*/, ""), seen));
      box.append(p);
    } else {
      box.append(inline(el("p", i ? "" : "key"), line, seen));
    }
  });
}

/** 질문한 순간의 배열을 작은 블록으로 보여 줘서, 화면을 넘겨도 어느 단계의 설명인지 알 수 있게 한다. */
function snapshot() {
  const s = panels[0].steps[index];
  const box = el("div", "about");
  const cells = el("div", "cells");
  cells.append(...s.array.map((value, k) => el("i", s.marks[k] || (s.done.includes(k) ? "done" : ""), value)));
  box.append(el("b", "", `${current.name} ${index + 1}단계`), cells);
  return box;
}

function setBusy(busy) {
  for (const b of document.querySelectorAll(".chat button, #explain")) b.disabled = busy;
  $("log").setAttribute("aria-busy", busy); // 다 쓴 뒤에 한 번만 읽어 준다
}

async function ask(question) {
  if (!total) return;
  stop();
  setBusy(true);
  const turn = el("article", "turn");
  const card = el("div", "answer");
  const body = el("div", "body");
  body.append(el("p", "thinking", "설명을 쓰고 있어요"));
  card.append(snapshot(), body);
  turn.append(el("p", "user", question), card);
  $("log").append(turn);
  // 새 질문이 맨 위에 오게 해서 답을 첫 줄부터 읽을 수 있다
  $("log").scrollTop = turn.offsetTop;
  turn.scrollIntoView({ block: "nearest", behavior: game.calm.matches ? "auto" : "smooth" });
  let answer = "";
  try {
    const res = await post("/api/chat", { ...input, step: index, question, history });
    await readEvents(res, (event) => {
      answer += event.text;
      renderAnswer(body, answer);
    });
    if (!answer) throw new Error("답변을 받지 못했습니다. 다시 물어봐 주세요.");
    history = [...history, { role: "user", content: question }, { role: "assistant", content: answer.slice(0, 8000) }].slice(-20);
  } catch (e) {
    if (!answer) card.remove();
    turn.append(el("p", "error", e.message));
  } finally {
    setBusy(false);
    $("log").scrollTop = turn.offsetTop;
    turn.scrollIntoView({ block: "nearest", behavior: game.calm.matches ? "auto" : "smooth" });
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
      game.sound(right ? "right" : "wrong");
      game.quiz(right);
      buttons.forEach((other, n) => {
        other.disabled = true;
        if (n === quiz.answer) { other.classList.add("right"); other.textContent += " (정답)"; }
        else if (n === k) { other.classList.add("wrong"); other.textContent += " (내 답)"; }
      });
      const explain = el("div", `explain ${right ? "" : "missed"}`);
      explain.append(el("b", "", right ? "맞았습니다!" : "아쉽지만 틀렸습니다"), el("span", "", quiz.explanation));
      $("quiz").append(explain);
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

for (const b of $("modes").children) b.addEventListener("click", () => setMode(b.dataset.mode));
$("rival").addEventListener("change", () => { total = 0; load(); });
$("quiz-next").addEventListener("click", nextQuiz);
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.target.closest("input, select, dialog")) return;
  if (mode === "challenge") {
    if (/^[1-3]$/.test(e.key)) answerChallenge(Number(e.key) - 1);
    return;
  }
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
for (const b of [...$("suggest").children, $("explain")]) b.addEventListener("click", () => ask(b.dataset.ask || b.textContent));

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
  $("modes").firstElementChild.setAttribute("aria-pressed", true);
  select("bubble");
  startAgent();
})();
