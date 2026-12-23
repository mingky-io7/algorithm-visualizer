// 경험치, 레벨, 배지, 효과음, 색종이. 화면 조작은 app.js가 맡고 여기서는 window.game만 내보낸다.
window.game = (() => {
  const $ = (id) => document.getElementById(id);
  const STORE = "algorithm-steps-game";
  const LEVEL_XP = 100;
  const SORTS = ["bubble", "selection", "insertion", "merge", "quick"];
  const SEARCHES = ["linear", "binary"];
  const ALL = [...SORTS, ...SEARCHES];
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const hasAll = (list, keys) => keys.every((k) => list.includes(k));

  const BADGES = [
    ["첫 관람", "알고리즘 하나를 재생으로 끝까지 보기", (s) => s.watched.length >= 1],
    ["정렬 박사", "정렬 5가지를 모두 끝까지 보기", (s) => hasAll(s.watched, SORTS)],
    ["탐색 박사", "탐색 2가지를 모두 끝까지 보기", (s) => hasAll(s.watched, SEARCHES)],
    ["첫 도전 성공", "도전을 한 번 성공하기", (s) => s.cleared.length >= 1],
    ["완벽한 도전", "하트 3개를 지키고 도전 성공하기", (s) => s.flawless],
    ["10연속 정답", "도전에서 10번 연속으로 맞히기", (s) => s.combo >= 10],
    ["퀴즈왕", "AI 퀴즈를 3번 연속으로 맞히기", (s) => s.quizBest >= 3],
    ["블록 마스터", "7가지 알고리즘 도전을 모두 성공하기", (s) => hasAll(s.cleared, ALL)],
  ];

  // ---------- 저장 ----------

  function clean(raw) {
    const s = raw && typeof raw === "object" ? raw : {};
    const number = (v) => (Number.isFinite(v) && v > 0 ? Math.floor(v) : 0);
    const keys = (v) => (Array.isArray(v) ? ALL.filter((k) => v.includes(k)) : []);
    return {
      xp: number(s.xp), watched: keys(s.watched), cleared: keys(s.cleared), flawless: s.flawless === true,
      combo: number(s.combo), quizNow: number(s.quizNow), quizBest: number(s.quizBest), muted: s.muted === true,
    };
  }

  function read() {
    try {
      return clean(JSON.parse(localStorage.getItem(STORE)));
    } catch {
      return clean(null); // 저장이 막혔거나 값이 깨졌으면 새로 시작한다
    }
  }

  let state = read();

  function save() {
    try {
      localStorage.setItem(STORE, JSON.stringify(state));
    } catch {
      // 저장이 막힌 브라우저에서는 이번 방문 동안만 기록한다
    }
  }

  const level = (s) => Math.floor(s.xp / LEVEL_XP) + 1;

  /** 기록을 바꾸고, 그 결과 새로 얻은 배지와 레벨을 알린다. */
  function update(change) {
    const before = { level: level(state), badges: BADGES.map(([, , test]) => test(state)) };
    change(state);
    save();
    render();
    const news = BADGES.filter(([, , test], i) => test(state) && !before.badges[i]).map(([name]) => `새 배지: ${name}`);
    if (level(state) > before.level) news.unshift(`레벨 ${level(state)}이 되었습니다!`);
    if (news.length) {
      news.forEach(toast);
      sound("level");
      confetti();
    }
  }

  // ---------- 화면 ----------

  function render() {
    $("level").textContent = `레벨 ${level(state)}`;
    $("xp-bar").style.width = `${state.xp % LEVEL_XP}%`;
    $("xp-text").textContent = `${state.xp % LEVEL_XP} / ${LEVEL_XP}`;
    const got = BADGES.filter(([, , test]) => test(state)).length;
    $("badges").textContent = `배지 ${got}/${BADGES.length}`;
    $("sound").textContent = state.muted ? "소리 꺼짐" : "소리 켜짐";
    $("sound").setAttribute("aria-pressed", !state.muted);
    $("badge-list").replaceChildren(...BADGES.map(([name, how, test]) => {
      const li = document.createElement("li");
      li.className = test(state) ? "got" : "";
      const title = document.createElement("b");
      title.textContent = name;
      const text = document.createElement("span");
      text.textContent = test(state) ? `획득! ${how}` : how;
      li.append(title, text);
      return li;
    }));
  }

  function toast(text) {
    const p = document.createElement("p");
    p.textContent = text;
    $("toasts").append(p);
    setTimeout(() => p.remove(), 4000);
  }

  function confetti() {
    if (calm.matches) return;
    const box = document.createElement("div");
    box.className = "confetti";
    box.setAttribute("aria-hidden", "true");
    document.body.append(box);
    for (let i = 0; i < 36; i++) {
      const piece = document.createElement("i");
      piece.style.left = `${Math.random() * 100}%`;
      piece.style.background = ["#e23b2e", "#2f62e8", "#fff3cf", "#ff9a1f"][i % 4];
      box.append(piece);
      piece.animate([
        { transform: "translateY(-40px) rotate(0deg)" },
        { transform: `translate(${Math.random() * 160 - 80}px, 105vh) rotate(${Math.random() * 720 - 360}deg)` },
      ], { duration: 1000 + Math.random() * 500, easing: "ease-in", fill: "both" });
    }
    setTimeout(() => box.remove(), 1600);
  }

  // ---------- 소리 ----------

  // [주파수, 시작(초), 길이(초), 파형]
  const SOUNDS = {
    compare: [[520, 0, 0.05, "triangle"]],
    move: [[260, 0, 0.09, "square"], [390, 0.06, 0.09, "square"]],
    right: [[660, 0, 0.09, "triangle"], [880, 0.08, 0.14, "triangle"]],
    wrong: [[220, 0, 0.14, "sawtooth"], [160, 0.12, 0.2, "sawtooth"]],
    finish: [[523, 0, 0.12, "triangle"], [659, 0.1, 0.12, "triangle"], [784, 0.2, 0.25, "triangle"]],
    level: [[523, 0, 0.1, "square"], [659, 0.09, 0.1, "square"], [784, 0.18, 0.1, "square"], [1047, 0.27, 0.3, "square"]],
  };
  let audio = null;

  function sound(name) {
    // 사용자가 한 번이라도 누르기 전에는 브라우저가 소리를 막는다
    if (state.muted || !navigator.userActivation?.hasBeenActive) return;
    try {
      audio ??= new AudioContext();
      if (audio.state === "suspended") audio.resume();
      for (const [frequency, start, length, type] of SOUNDS[name]) {
        const t = audio.currentTime + start;
        const osc = audio.createOscillator();
        const gain = audio.createGain();
        osc.type = type;
        osc.frequency.value = frequency;
        gain.gain.setValueAtTime(type === "triangle" ? 0.08 : 0.03, t);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
        osc.connect(gain).connect(audio.destination);
        osc.start(t);
        osc.stop(t + length);
      }
    } catch {
      // 소리를 낼 수 없는 기기에서는 조용히 넘어간다
    }
  }

  // ---------- 단추 ----------

  $("sound").addEventListener("click", () => {
    state.muted = !state.muted;
    save();
    render();
    sound("right");
  });

  let armed = false;
  function disarm() {
    armed = false;
    $("reset").textContent = "기록 지우기";
  }
  $("badges").addEventListener("click", () => { disarm(); $("badge-box").showModal(); });
  $("badge-close").addEventListener("click", () => $("badge-box").close());
  $("reset").addEventListener("click", () => {
    if (!armed) {
      armed = true;
      $("reset").textContent = "정말 지우려면 한 번 더 누르세요";
      return;
    }
    state = { ...clean(null), muted: state.muted };
    save();
    render();
    disarm();
  });

  render();

  return {
    calm, sound, confetti,
    watched(key) {
      if (state.watched.includes(key)) return;
      update((s) => { s.watched.push(key); s.xp += 15; });
      toast("처음 끝까지 봤습니다. 경험치 +15");
    },
    combo(n) {
      if (n > state.combo) update((s) => { s.combo = n; });
    },
    cleared(key, score, hearts) {
      update((s) => {
        s.xp += score;
        if (!s.cleared.includes(key)) s.cleared.push(key);
        if (hearts === 3) s.flawless = true;
      });
    },
    quiz(right) {
      update((s) => {
        s.quizNow = right ? s.quizNow + 1 : 0;
        s.quizBest = Math.max(s.quizBest, s.quizNow);
        if (right) s.xp += 20;
      });
    },
  };
})();
