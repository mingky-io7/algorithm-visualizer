// 서버 없이 열었을 때 서버(app.py, tutor.py, agent.py)가 하던 일을 브라우저에서 한다.
// 화면 코드가 부르는 /api/... 요청을 가로채므로 화면 코드는 서버용과 같다.
// 지시문과 형식(DATA)은 build_html.py가 파이썬 코드에서 뽑아 넣는다.
window.standalone = true;
{
  const { algorithms, model, prompts, schemas, tools, limits, topics } = DATA;
  const info = Object.fromEntries(algorithms.map((a) => [a.key, a]));
  const realFetch = window.fetch.bind(window);
  const pick = (list) => list[Math.floor(Math.random() * list.length)];

  class AiError extends Error {}

  // ---------- API 키: 이 탭을 닫으면 사라진다 ----------

  const KEY = "gemini-key";
  let apiKey = "";
  try { apiKey = sessionStorage.getItem(KEY) || ""; } catch { /* 저장이 막혀도 이번 화면에서는 쓸 수 있다 */ }

  const box = document.createElement("dialog");
  box.id = "key-box";
  box.setAttribute("aria-labelledby", "key-title");
  box.innerHTML = `
    <form method="dialog">
      <h2 id="key-title">AI 키 넣기</h2>
      <p>실험 Agent, AI 도우미, AI 퀴즈에는 Gemini API 키가 필요합니다. 키는 <a href="https://aistudio.google.com/api-keys" target="_blank" rel="noopener">Google AI Studio</a>에서 무료로 만들 수 있습니다.</p>
      <label>Gemini API 키 <input id="key-input" type="password" autocomplete="off"></label>
      <p>키는 이 탭에만 보관하고 Google에만 보냅니다. 탭을 닫으면 지워집니다. 입력한 내용은 Google 제품 개선에 쓰일 수 있으니 개인정보는 적지 마세요.</p>
      <div class="row"><button class="main" value="save">저장</button><button value="cancel" formnovalidate>닫기</button></div>
    </form>`;
  document.body.append(box);
  const keyButton = document.createElement("button");
  keyButton.type = "button";
  keyButton.id = "key-open";
  document.querySelector(".hud").append(keyButton);
  const showKey = () => { keyButton.textContent = apiKey ? "AI 키 있음" : "AI 키 넣기"; };
  showKey();
  keyButton.addEventListener("click", () => { box.returnValue = ""; $("key-input").value = apiKey; box.showModal(); });
  box.addEventListener("close", () => {
    if (box.returnValue === "save") {
      apiKey = $("key-input").value.trim();
      try { sessionStorage.setItem(KEY, apiKey); } catch { /* 위와 같다 */ }
      showKey();
    }
    $("key-input").value = "";
  });

  // ---------- Gemini ----------

  async function gemini(method, body, signal) {
    if (!apiKey) throw new AiError("AI 기능을 쓰려면 오른쪽 위 'AI 키 넣기'에서 Gemini API 키를 넣어 주세요.");
    let res;
    try {
      res = await realFetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:${method}`, {
        method: "POST", headers: { "Content-Type": "application/json", "x-goog-api-key": apiKey }, body: JSON.stringify(body), signal,
      });
    } catch (e) {
      if (signal?.aborted) throw e;
      throw new AiError("Gemini에 연결하지 못했습니다. 인터넷 연결과 API 키를 확인해 주세요.");
    }
    if (res.ok) return res;
    const { error } = await res.json().catch(() => ({}));
    if (res.status === 401 || res.status === 403 || error?.message?.includes("API key")) throw new AiError("Gemini API 키가 올바르지 않습니다. 키를 다시 확인해 주세요.");
    if (res.status === 429) throw new AiError("Gemini 무료 사용 한도에 도달했습니다. 잠시 뒤에 다시 시도해 주세요.");
    throw new AiError(`Gemini 서버가 오류를 보냈습니다(${res.status}). 잠시 뒤에 다시 시도해 주세요.`);
  }

  const system = (text) => ({ parts: [{ text }] });
  const said = (role, text) => ({ role, parts: [{ text }] });
  const textOf = (chunk) => (chunk.candidates?.[0]?.content?.parts ?? []).filter((p) => !p.thought).map((p) => p.text ?? "").join("");

  /** 형식에 맞는 답을 받는다. 형식이 틀리면 한 번만 다시 요청한다. */
  async function generateJson(prompt, instruction, schema, check, failure, signal) {
    for (let i = 0; i < 2; i++) {
      const res = await gemini("generateContent", {
        contents: [said("user", prompt)], systemInstruction: system(instruction),
        generationConfig: { responseMimeType: "application/json", responseJsonSchema: schema },
      }, signal);
      const answer = await res.json();
      try {
        return check(JSON.parse(textOf(answer)));
      } catch { /* 다시 요청한다 */ }
    }
    throw new AiError(failure);
  }

  // ---------- AI 도우미와 퀴즈 ----------

  async function* chat(req, signal) {
    const steps = runSteps(req.algorithm, req.numbers, req.target);
    const now = steps[req.step];
    const a = info[req.algorithm];
    const question = ["<화면 상태>", `알고리즘: ${a.name}`, `처음 배열: ${listText(req.numbers)}`,
      ...(a.kind === "search" ? [`찾는 값: ${req.target}`] : []),
      `현재 단계: ${req.step + 1} / ${steps.length}`, `현재 배열: ${listText(now.array)}`, `단계 설명: ${now.message}`,
      "코드:", a.code, "</화면 상태>", "", req.question].join("\n");
    const res = await gemini("streamGenerateContent?alt=sse", {
      contents: [...req.history.map((m) => said(m.role === "assistant" ? "model" : "user", m.content)), said("user", question)],
      systemInstruction: system(prompts.chat),
    }, signal);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    let reason = null;
    for (;;) {
      const { value, done } = await reader.read();
      buffer += done ? "\n" : value;
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const chunk = JSON.parse(line.slice(5));
        const text = textOf(chunk);
        if (text) yield { text };
        reason = chunk.candidates?.[0]?.finishReason ?? reason;
      }
      if (done) break;
    }
    if (reason !== "STOP") throw new AiError("답변이 완성되지 않았습니다. 질문을 바꿔서 다시 물어봐 주세요.");
  }

  function checkQuiz(q) {
    const texts = [q.question, q.explanation, ...q.choices];
    if (q.choices.length !== 4 || new Set(q.choices.map((c) => c.trim())).size !== 4
      || !texts.every((t) => typeof t === "string" && t.trim()) || ![0, 1, 2, 3].includes(q.answer)) throw new Error("형식이 다릅니다");
    const correct = q.choices[q.answer];
    const choices = q.choices.map((c) => [Math.random(), c]).sort((x, y) => x[0] - y[0]).map(([, c]) => c);
    return { ...q, choices, answer: choices.indexOf(correct) };
  }

  function quiz(req, signal) {
    const a = info[req.algorithm];
    const c = a.complexity;
    const lines = ["<자료>", `알고리즘: ${a.name}`, `설명: ${a.summary}`,
      `시간 복잡도: 최선 ${c.best}, 평균 ${c.average}, 최악 ${c.worst}`, `추가 메모리: ${c.space}`, "코드:", a.code, "</자료>",
      `주제: ${pick(topics)}`];
    if (req.asked.length) lines.push("이미 낸 문제이니 다른 내용으로 내세요:", ...req.asked.map((q) => `- ${q}`));
    return generateJson(lines.join("\n"), prompts.quiz, schemas.quiz, checkQuiz, "문제를 만들지 못했습니다. 다시 시도해 주세요.", signal);
  }

  // ---------- 실험 Agent ----------

  const waiting = new Map(); // 승인을 기다리는 계획. 승인하면 꺼내 쓰므로 한 번만 실행된다
  let planCount = 0;

  function take(id) {
    const found = waiting.get(id);
    waiting.delete(id);
    return found;
  }

  async function makePlan(req, signal) {
    const old = take(req.plan_id);
    const lines = [`학생의 목표: ${req.goal}`, "쓸 수 있는 알고리즘:", ...algorithms.map((a) => `- ${a.key}: ${a.name} (${a.kind})`)];
    if (old && req.feedback) {
      lines.push(`이전 계획의 완료 조건: ${conditionText(old.plan, info)}`, `이전 계획의 순서: ${JSON.stringify(old.plan.steps)}`, `학생이 요청한 수정: ${req.feedback}`);
    }
    const plan = await generateJson(lines.join("\n"), prompts.plan, schemas.plan, (p) => checkPlan(p, info),
      "실험 계획을 만들지 못했습니다. 목표를 더 구체적으로 적어 주세요.", signal);
    if (!plan.possible) return { possible: false, reason: plan.reason };
    const id = `plan-${++planCount}`;
    waiting.set(id, { goal: req.goal, plan });
    return {
      possible: true, plan_id: id, condition: conditionText(plan, info), steps: plan.steps, algorithm: plan.algorithm, rival: plan.rival,
      tools: Object.fromEntries(tools.map((t) => [t.name, t.description])), max_turns: limits.turns,
    };
  }

  function checkArgs(tool, args) {
    const isInt = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;
    const stop = (why) => { throw new Error(`입력이 올바르지 않습니다: ${why}`); };
    if (typeof args.why !== "string") stop("이유(why)가 없습니다");
    if (tool === "make_array") {
      if (!["sorted", "reversed", "nearly_sorted", "random", "same"].includes(args.pattern)) stop("없는 모양입니다");
      if (!isInt(args.length, 2, 16)) stop("길이는 2~16입니다");
      return;
    }
    if (!Array.isArray(args.numbers) || !isInt(args.numbers.length, 2, 16) || !args.numbers.every((v) => isInt(v, 1, 99))) stop("배열은 1~99 정수 2~16개입니다");
    args.target ??= null;
    if (args.target !== null && !isInt(args.target, 1, 99)) stop("찾을 값은 1~99입니다");
    const keys = { run_algorithm: [args.algorithm], compare_algorithms: [args.first, args.second], submit_answer: [] }[tool];
    if (!keys.every((key) => Object.hasOwn(info, key))) stop("없는 알고리즘입니다");
  }

  function makeArray(pattern, length) {
    if (pattern === "same") return Array(length).fill(1 + Math.floor(Math.random() * 99));
    const pool = range(1, 100);
    const numbers = range(0, length).map(() => pool.splice(Math.floor(Math.random() * pool.length), 1)[0]);
    if (pattern !== "random") numbers.sort((x, y) => (pattern === "reversed" ? y - x : x - y));
    if (pattern === "nearly_sorted") {
      const i = Math.floor(Math.random() * (length - 1));
      [numbers[i], numbers[i + 1]] = [numbers[i + 1], numbers[i]];
    }
    return numbers;
  }

  function useTool(name, args) {
    if (name === "make_array") return { numbers: makeArray(args.pattern, args.length) };
    if (name === "run_algorithm") return measure(args.algorithm, args.numbers, args.target);
    return Object.fromEntries([args.first, args.second].map((key) => [key, measure(key, args.numbers, args.target)]));
  }

  async function* runAgent({ goal, plan }, signal) {
    const contents = [said("user", [`목표: ${goal}`, `완료 조건: ${conditionText(plan, info)}`, "승인된 계획:",
      ...plan.steps.map((s) => `- ${s}`), `AI 호출은 최대 ${limits.turns}번입니다.`].join("\n"))];
    let used = 0;
    for (let turn = 0; turn < limits.turns; turn++) {
      const res = await gemini("generateContent", {
        contents, systemInstruction: system(prompts.run),
        tools: [{ functionDeclarations: tools }], toolConfig: { functionCallingConfig: { mode: "ANY" } },
      }, signal);
      const content = (await res.json()).candidates?.[0]?.content;
      const calls = (content?.parts ?? []).filter((p) => p.functionCall).map((p) => p.functionCall);
      if (!calls.length) throw new AiError("Agent가 다음 행동을 정하지 못했습니다. 다시 실행해 주세요.");
      contents.push(content); // 받은 그대로 돌려줘야 대화가 이어진다
      const replies = [];
      for (const call of calls) {
        if (++used > limits.tools) {
          yield { type: "done", ok: false, text: `도구를 ${limits.tools}번 썼지만 조건을 만족하는 배열을 찾지 못했습니다.` };
          return;
        }
        const args = { ...call.args };
        let output;
        try {
          if (!tools.some((t) => t.name === call.name)) throw new Error("없는 도구입니다");
          checkArgs(call.name, args);
          if (call.name === "submit_answer") {
            const check = verifyPlan(plan, args.numbers, args.target, info);
            yield { type: "check", numbers: args.numbers, target: args.target, ...check };
            if (check.ok) {
              yield { type: "done", ok: true, numbers: args.numbers, target: args.target, text: args.why, check };
              return;
            }
            output = { verified: false, ...check };
          } else {
            output = useTool(call.name, args);
          }
        } catch (e) {
          output = { error: e.message };
        }
        if (!("verified" in output)) yield { type: "tool", name: call.name, input: args, output };
        replies.push({ functionResponse: { ...(call.id && { id: call.id }), name: call.name, response: output } });
      }
      contents.push({ role: "user", parts: replies });
    }
    yield { type: "done", ok: false, text: `AI를 ${limits.turns}번 불렀지만 조건을 만족하는 배열을 찾지 못했습니다.` };
  }

  // ---------- 서버 대신 답하기 ----------

  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

  function stream(events, signal) {
    const encoder = new TextEncoder();
    return new Response(new ReadableStream({
      async pull(controller) {
        try {
          const { value, done } = await events.next();
          if (done) controller.close();
          else controller.enqueue(encoder.encode(`${JSON.stringify(value)}\n`));
        } catch (e) {
          if (signal?.aborted) return controller.error(e);
          const error = e instanceof AiError ? e.message : "예상하지 못한 문제가 생겼습니다. 다시 시도해 주세요.";
          controller.enqueue(encoder.encode(`${JSON.stringify({ error })}\n`));
          controller.close();
        }
      },
    }));
  }

  async function answer(path, req, signal) {
    if (path === "/api/algorithms") return json(algorithms);
    if (path === "/api/run") return json({ steps: runSteps(req.algorithm, req.numbers, req.target) });
    if (path === "/api/chat") return stream(chat(req, signal), signal);
    if (path === "/api/quiz") return json(await quiz(req, signal));
    if (path === "/api/agent/plan") return json(await makePlan(req, signal));
    const approved = take(req.plan_id);
    if (!approved) return json({ detail: "승인할 계획이 없습니다. 계획을 다시 만들어 주세요." }, 409);
    return stream(runAgent(approved, signal), signal);
  }

  window.fetch = async (url, options = {}) => {
    if (typeof url !== "string" || !url.startsWith("/api/")) return realFetch(url, options);
    try {
      return await answer(url, options.body ? JSON.parse(options.body) : null, options.signal);
    } catch (e) {
      if (e instanceof AiError) return json({ detail: e.message }, 503);
      throw e;
    }
  };
}
