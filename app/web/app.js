/* LastNighter page logic: no framework, one file. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const ICON = {
  check: '<svg viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5"/></svg>',
  alert: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v4m0 4h.01"/></svg>',
  spark: '<svg viewBox="0 0 24 24"><path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M5.6 18.4l2.8-2.8M15.6 8.4l2.8-2.8"/></svg>',
  shuffle: '<svg viewBox="0 0 24 24"><path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/></svg>',
  download: '<svg viewBox="0 0 24 24"><path d="M12 4v12m0 0-4-4m4 4 4-4M4 20h16"/></svg>',
  redo: '<svg viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/></svg>',
  arrow: '<svg viewBox="0 0 24 24"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>',
  copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>',
  quiz: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.5-3 4.5M12 17.5h.01"/></svg>',
  chat: '<svg viewBox="0 0 24 24"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>',
};

const S = { session: null, text: "", title: "", src: "file", file: null, done: {}, busy: {}, quiz: null, qn: 8 };

/* ------------------------------------------------------------------ talking to the server */
class ApiError extends Error {}

async function api(path, body, { form = false, tries = 4 } = {}) {
  for (let attempt = 1; ; attempt++) {
    let res, data = null;
    try {
      res = await fetch(path, form ? { method: "POST", body } :
        { method: body ? "POST" : "GET", headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
      if ((res.headers.get("content-type") || "").includes("json")) data = await res.json();
    } catch (e) { res = null; }

    if (res && res.ok && data) return data;
    if (res && res.status === 410 && !form && S.text) {        // server restarted: send the notes again, then retry
      await reload();
      body = { ...body, session: S.session };
      continue;
    }
    if (res && data && data.error) throw new ApiError(data.error);    // our own server answered: show its message
    // No JSON (the host's "waking up" / "bad gateway" page) or a network blip: wait and try again.
    if (attempt >= tries) throw new ApiError(data?.error || "The server is busy or waking up. Please try again in a minute.");
    toast(attempt === 1 ? "The server is waking up. Hang on a moment…" : "Still waking up, trying again…");
    await sleep(3000 * attempt);
  }
}

async function reload() {
  const fd = new FormData();
  fd.append("text", S.text);
  const d = await api("/api/load", fd, { form: true });
  S.session = d.session;
}

function toast(msg, err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.innerHTML = (err ? ICON.alert : ICON.spark) + `<span>${esc(msg)}</span>`;
  $("#toasts").append(t);
  setTimeout(() => t.remove(), 4500);
}

/* ------------------------------------------------------------------ loading notes */
function setSource(src) {
  S.src = src;
  $$(".seg-btn").forEach((b) => { b.classList.toggle("active", b.dataset.src === src); b.setAttribute("aria-selected", b.dataset.src === src); });
  $$("[data-pane]").forEach((p) => (p.hidden = p.dataset.pane !== src));
  if (src === "text") $("#text").focus();
}
$$(".seg-btn").forEach((b) => b.addEventListener("click", () => setSource(b.dataset.src)));

function pickFile(f) {
  if (!f) return;
  S.file = f;
  $("#drop").classList.add("has");
  $("#drop-main").innerHTML = `<b>${esc(f.name)}</b> · ${(f.size / 1024).toFixed(0)} KB`;
  formMsg("");
}
$("#file").addEventListener("change", (e) => pickFile(e.target.files[0]));
const drop = $("#drop");
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => pickFile(e.dataTransfer.files[0]));

function formMsg(m) { const el = $("#load-msg"); el.textContent = m; el.hidden = !m; }

function setBusy(btn, on, label) {
  btn.disabled = on;
  if (on) { btn.dataset.html = btn.innerHTML; btn.innerHTML = `<span class="spin"></span><span>${label}</span>`; }
  else if (btn.dataset.html) btn.innerHTML = btn.dataset.html;
}

async function analyse() {
  const btn = $("#go");
  const fd = new FormData();
  const text = $("#text").value.trim();
  if (S.src === "file" && S.file) fd.append("file", S.file);
  else if (text) fd.append("text", text);
  else return formMsg(S.src === "file" ? "Choose a file first, or paste your notes." : "Paste some notes first.");
  formMsg("");
  setBusy(btn, true, "Reading your notes…");
  try {
    const d = await api("/api/load", fd, { form: true });
    const title = (S.src === "text" && (text.match(/^#\s+(.+)$/m) || [])[1]) || (S.src === "file" && S.file?.name.replace(/\.[^.]+$/, "")) || "Your notes";
    openWorkspace(d, title);
  } catch (e) {
    formMsg(e.message);
  } finally {
    setBusy(btn, false);
  }
}
$("#go").addEventListener("click", analyse);

$$("[data-example]").forEach((b) => b.addEventListener("click", async () => {
  try {
    const d = await api(`/api/example/${b.dataset.example}`);
    $("#text").value = d.text;
    setSource("text");
    analyse();
  } catch (e) { formMsg(e.message); }
}));

function openWorkspace(d, title) {
  Object.assign(S, { session: d.session, text: d.text, title, done: {}, busy: {}, quiz: null });
  $("#notes-title").textContent = title;
  $("#st-words").textContent = d.words.toLocaleString();
  $("#st-sections").textContent = d.sections;
  $("#st-terms").textContent = d.terms.length;
  $("#terms").innerHTML = d.terms.map((t) => `<span class="term">${esc(t)}</span>`).join("");
  $("#trim-note").hidden = !d.trimmed;
  $("#chat").innerHTML = "";
  const nice = (t) => (t === t.toUpperCase() ? t : t.toLowerCase());
  $("#suggest").innerHTML = d.terms.slice(0, 3).map((t) => `Tell me about the ${nice(t)}`.replace(/the (\w+s)$/, "$1"))
    .map((q) => `<button class="chip" data-q="${esc(q)}">${esc(q)}</button>`).join("");
  $$("#p-summary, #p-cards, #p-quiz").forEach((p) => (p.innerHTML = ""));
  $("#start").hidden = true;
  $("#workspace").hidden = false;
  window.scrollTo({ top: 0 });
  showTab("summary");
}

$("#change").addEventListener("click", () => {
  $("#workspace").hidden = true;
  $("#start").hidden = false;
  window.scrollTo({ top: 0, behavior: "smooth" });
});

/* ------------------------------------------------------------------ tabs */
function showTab(name) {
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  ["summary", "cards", "quiz", "ask"].forEach((n) => ($(`#p-${n}`).hidden = n !== name));
  if (name === "summary" && !S.done.summary) runSummary();
  if (name === "cards" && !S.done.cards) runCards();
  if (name === "quiz" && !S.quiz && !S.busy.quiz) quizSetup();
  if (name === "ask") askIntro();
}
$$(".tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));

function busy(title, sub, lines = 6) {
  return `<div class="card busy"><div class="busy-top"><span class="pulse"></span><div>${esc(title)}<div class="busy-sub">${esc(sub)}</div></div></div>`
    + Array.from({ length: lines }, (_, i) => `<div class="sk" style="width:${[92, 80, 86, 64, 90, 72, 84][i % 7]}%"></div>`).join("") + "</div>";
}
function failed(panel, msg, retry) {
  panel.innerHTML = `<div class="card state err"><div class="big">${ICON.alert}</div><h3>That didn't work</h3><p>${esc(msg)}</p>
    <button class="btn primary">${ICON.redo}Try again</button></div>`;
  $("button", panel).addEventListener("click", retry);
}

/* ------------------------------------------------------------------ summary */
async function runSummary() {
  const p = $("#p-summary");
  S.busy.summary = true;
  p.innerHTML = busy("Writing your revision summary…", "Grouping the key points by topic. This takes a few seconds.");
  try {
    const d = await api("/api/summary", { session: S.session });
    S.done.summary = d;
    const remember = d.remember.length ? `<div class="card remember"><h3>★ If you remember only three things</h3><ol>${d.remember.map((r) => `<li>${esc(r)}</li>`).join("")}</ol></div>` : "";
    p.innerHTML = `<div class="bar"><h2>Revision summary</h2><div class="actions"><span class="meta">${d.sections.length} topics · made in ${d.seconds}s</span>
      <button class="btn ghost" id="copy-sum">${ICON.copy}Copy</button><button class="btn ghost" id="redo-sum">${ICON.redo}Redo</button></div></div>
      ${remember}<div class="sections">${d.sections.map((s, i) => `<article class="card section"><h3><span class="num">${i + 1}</span>${esc(s.title)}</h3>
      <ul>${s.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul></article>`).join("")}</div>`;
    $("#redo-sum").onclick = runSummary;
    $("#copy-sum").onclick = () => {
      const txt = (d.remember.length ? "Remember:\n" + d.remember.map((r) => "- " + r).join("\n") + "\n\n" : "")
        + d.sections.map((s) => s.title + "\n" + s.bullets.map((b) => "- " + b).join("\n")).join("\n\n");
      navigator.clipboard.writeText(txt).then(() => toast("Summary copied."));
    };
  } catch (e) { failed(p, e.message, runSummary); }
  S.busy.summary = false;
}

/* ------------------------------------------------------------------ flashcards */
async function runCards() {
  const p = $("#p-cards");
  p.innerHTML = busy("Making your flashcards…", "Finding abbreviations, definitions and key terms in your notes.", 5);
  try {
    const d = await api("/api/flashcards", { session: S.session });
    S.done.cards = d;
    if (!d.cards.length) {
      p.innerHTML = `<div class="card state"><div class="big">${ICON.spark}</div><h3>No flashcards found</h3><p>Try longer notes with a few definitions.</p></div>`;
      return;
    }
    drawDeck(d.cards, d.seconds);
  } catch (e) { failed(p, e.message, runCards); }
}

function drawDeck(cards, seconds) {
  const p = $("#p-cards");
  p.innerHTML = `<div class="bar"><h2>${cards.length} flashcards</h2><div class="actions"><span class="meta">Tap a card to flip it${seconds ? ` · made in ${seconds}s` : ""}</span>
    <button class="btn ghost" id="shuf">${ICON.shuffle}Shuffle</button><button class="btn soft" id="dl">${ICON.download}Download for Anki / Quizlet</button></div></div>
    <div class="deck">${cards.map((c) => `<div class="flip" role="button" tabindex="0" aria-label="Flashcard: ${esc(c.front)}"><div class="flip-in">
      <div class="face front"><span class="tag">Question</span><div class="q">${esc(c.front)}</div><span class="origin">${esc(c.how)}</span></div>
      <div class="face back"><span class="tag">Answer</span><div class="a">${esc(c.back)}</div><span class="origin">tap to flip back</span></div>
    </div></div>`).join("")}</div>`;
  $$(".flip", p).forEach((f) => {
    f.addEventListener("click", () => f.classList.toggle("on"));
    f.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); f.classList.toggle("on"); } });
  });
  $("#shuf").onclick = () => drawDeck([...cards].sort(() => Math.random() - 0.5));
  $("#dl").onclick = () => {
    const cell = (s) => `"${String(s).replace(/"/g, '""')}"`;
    const csv = "Front,Back\n" + cards.map((c) => cell(c.front) + "," + cell(c.back)).join("\n");
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" })), download: "lastnighter-flashcards.csv" });
    a.click();
    URL.revokeObjectURL(a.href);
  };
}

/* ------------------------------------------------------------------ quiz */
function quizSetup() {
  const p = $("#p-quiz");
  p.innerHTML = `<div class="card quiz-setup"><div class="state" style="padding:0 0 6px"><div class="big">${ICON.quiz}</div></div>
    <h2>Practice quiz</h2><p>Multiple-choice questions written from your notes, each one checked before you see it, plus fill-in-the-blanks.</p>
    <div class="count" role="radiogroup" aria-label="Number of questions">${[6, 8, 10].map((n) => `<button data-n="${n}" class="${n === S.qn ? "active" : ""}">${n} questions</button>`).join("")}</div><br>
    <button class="btn primary lg" id="start-quiz">Start the quiz ${ICON.arrow}</button></div>`;
  $$(".count button", p).forEach((b) => b.addEventListener("click", () => { S.qn = +b.dataset.n; $$(".count button", p).forEach((x) => x.classList.toggle("active", x === b)); }));
  $("#start-quiz").onclick = runQuiz;
}

async function runQuiz() {
  const p = $("#p-quiz");
  S.busy.quiz = true;
  p.innerHTML = busy("Writing and checking your quiz…", "The AI writes extra questions, then each one is checked. Usually 5 to 25 seconds.", 7);
  try {
    const d = await api("/api/quiz", { session: S.session, n: S.qn });
    S.quiz = { items: d.items, stats: d.stats, i: 0, answers: [] };
    drawQuestion();
  } catch (e) { failed(p, e.message, runQuiz); }
  S.busy.quiz = false;
}

function drawQuestion() {
  const Q = S.quiz, it = Q.items[Q.i], p = $("#p-quiz"), total = Q.items.length;
  const blank = !it.options;
  const qhtml = blank ? esc(it.question).replace("_____", '<span style="border-bottom:2px solid var(--brand);padding:0 26px"></span>') : esc(it.question);
  p.innerHTML = `<div class="card qcard">
    <div class="qtop"><span>Question ${Q.i + 1} of ${total}</span><span class="badge">${esc(it.type)}</span></div>
    <div class="progress"><i style="width:${(Q.i / total) * 100}%"></i></div>
    <p class="qtext">${qhtml}</p>
    ${blank ? `<form class="blank" id="blank"><input id="blank-in" placeholder="Type the missing word(s)" autocomplete="off"><button class="btn primary">Check</button></form>`
      : `<div class="opts">${it.options.map((o, k) => `<button class="opt" data-k="${k}"><span class="l">${"ABCD"[k]}</span><span>${esc(o)}</span></button>`).join("")}</div>`}
    <div id="fb"></div>
    <div class="qnav"><button class="btn ghost" id="skip">Skip</button><button class="btn primary" id="next" hidden>${Q.i + 1 === total ? "See my score" : "Next question"} ${ICON.arrow}</button></div>
  </div>
  <p class="checked">${ICON.check}<span>The AI wrote ${Q.stats.written} questions. ${Q.stats.passed_rules} passed the rules, ${Q.stats.passed_check} passed the answer check and ${Q.stats.kept} were kept after removing near-duplicates. Question types come from our fine-tuned DistilBERT.</span></p>`;

  const finish = (verdict, given) => {
    Q.answers[Q.i] = { verdict, given };
    const msg = { correct: ["good", "Correct!"], almost: ["mid", "Almost. Check the spelling."], wrong: ["bad", "Not quite."] }[verdict];
    $("#fb").innerHTML = `<div class="fb ${msg[0]}"><b>${msg[1]}</b> The answer is <b>${esc(it.answer)}</b>.
      ${it.explanation ? `<span class="from">From your notes: “${esc(it.explanation)}”</span>` : ""}</div>`;
    $("#skip").hidden = true;
    $("#next").hidden = false;
    $("#next").focus();
  };
  if (blank) {
    $("#blank-in").focus();
    $("#blank").onsubmit = async (e) => {
      e.preventDefault();
      const given = $("#blank-in").value.trim();
      if (!given) return;
      $("#blank button").disabled = $("#blank-in").disabled = true;
      let verdict = given.toLowerCase() === it.answer.toLowerCase() ? "correct" : "wrong";
      try { verdict = (await api("/api/grade", { given, answer: it.answer })).verdict; } catch (_) {}
      finish(verdict, given);
    };
  } else {
    $$(".opt", p).forEach((b) => b.addEventListener("click", () => {
      const pick = it.options[+b.dataset.k];
      $$(".opt", p).forEach((x) => {
        x.disabled = true;
        const o = it.options[+x.dataset.k];
        x.classList.add(o === it.answer ? "right" : x === b ? "wrong" : "dim");
      });
      finish(pick === it.answer ? "correct" : "wrong", pick);
    }));
  }
  const go = () => { Q.i + 1 < total ? (Q.i++, drawQuestion()) : drawScore(); };
  $("#next").onclick = go;
  $("#skip").onclick = () => { Q.answers[Q.i] = { verdict: "skipped" }; go(); };
}

function drawScore() {
  const Q = S.quiz, total = Q.items.length;
  const right = Q.answers.filter((a) => a?.verdict === "correct").length;
  const pct = Math.round((right / total) * 100);
  const line = pct >= 80 ? "You're ready. Get some sleep!" : pct >= 50 ? "Nearly there. Review the ones you missed below." : "Worth another look. The answers are below, straight from your notes.";
  $("#p-quiz").innerHTML = `<div class="card done"><div class="ring" style="--p:${pct}"><div>${right}/${total}</div></div>
    <h2>${pct}% correct</h2><p>${line}</p>
    <button class="btn primary" id="again">${ICON.redo}New quiz</button>
    <div class="review">${Q.items.map((it, i) => {
      const a = Q.answers[i] || { verdict: "skipped" };
      const cls = a.verdict === "correct" ? "ok" : a.verdict === "skipped" ? "skip" : "no";
      return `<div class="rv ${cls}"><div class="rq">${i + 1}. ${esc(it.question)}</div><div class="ra">Answer: <b>${esc(it.answer)}</b>${a.given && a.verdict !== "correct" ? ` · you said “${esc(a.given)}”` : ""}</div></div>`;
    }).join("")}</div></div>`;
  $("#again").onclick = () => { S.quiz = null; quizSetup(); };
}

/* ------------------------------------------------------------------ ask your notes */
function askIntro() {
  if (!$("#chat").children.length && !$(".intro-ask")) {
    $("#chat").insertAdjacentHTML("beforebegin", `<div class="card intro-ask"><h3>Ask your notes</h3>
      <p>LastNighter finds the most relevant sentences with MiniLM, then answers from them. It won't make things up.</p></div>`);
  }
  setTimeout(() => $("#ask-in").focus(), 50);
}
$("#suggest").addEventListener("click", (e) => { const b = e.target.closest("[data-q]"); if (b) { $("#ask-in").value = b.dataset.q; $("#ask-form").requestSubmit(); } });

$("#ask-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#ask-in").value.trim();
  if (!q || S.busy.ask) return;
  S.busy.ask = true;
  $(".intro-ask")?.remove();
  $("#ask-in").value = "";
  const chat = $("#chat");
  chat.insertAdjacentHTML("beforeend", `<div class="msg me">${esc(q)}</div><div class="msg bot" id="typing"><span class="typing"><i></i><i></i><i></i></span></div>`);
  $("#typing").scrollIntoView({ behavior: "smooth", block: "nearest" });
  try {
    const d = await api("/api/ask", { session: S.session, question: q });
    const fix = d.changed ? `<div class="fix">I read this as “${esc(d.fixed)}” (spelling fixed).</div>` : "";
    $("#typing").outerHTML = d.answer
      ? `<div class="msg bot">${esc(d.answer)}${fix}<details><summary>From your notes (${d.sources.length})</summary>
          ${d.sources.map((s) => `<div class="src">${esc(s.text)}<em>match ${Math.round(s.score * 100)}%</em></div>`).join("")}</details></div>`
      : `<div class="msg bot none">I couldn't find that in your notes, so I won't guess. Try asking about one of the key terms.${fix}</div>`;
  } catch (err) {
    $("#typing").outerHTML = `<div class="msg bot none">${esc(err.message)}</div>`;
  }
  S.busy.ask = false;
  chat.lastElementChild.scrollIntoView({ behavior: "smooth", block: "nearest" });
});

/* ------------------------------------------------------------------ start */
api("/api/health").then((h) => {
  if (h.qtype_accuracy) $("#m-acc").textContent = (h.qtype_accuracy * 100).toFixed(1) + "%";
  if (!h.ai) toast("The AI key isn't set on the server yet, so summaries and quizzes won't work.", true);
}).catch(() => {});
