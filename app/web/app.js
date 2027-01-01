/* LastNighter page logic: no framework, one file. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fmt = (n) => Number(n).toLocaleString("en-US");
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
const level = (p) => (p >= 75 ? "good" : p >= 50 ? "mid" : "bad");
const COLOR = { good: "var(--good)", mid: "var(--warn)", bad: "var(--bad)" };
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : (word.endsWith("z") ? "zes" : "s")}`;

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
  upload: '<svg viewBox="0 0 24 24"><path d="M12 16V4m0 0L8 8m4-4 4 4M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg>',
  code: '<svg viewBox="0 0 24 24"><path d="m8 7-5 5 5 5M16 7l5 5-5 5"/></svg>',
  moon: '<svg viewBox="0 0 24 24"><path d="M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a7 7 0 0 0 11 11z"/></svg>',
  sun: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
};
const GITHUB = "https://github.com/sakinakazmi/LastNighter-NLP-Project";

const S = { session: null, text: "", title: "", notes: null, src: "file", file: null, route: "plan",
  summary: null, cards: null, seen: new Set(), quiz: null, qn: 8, lastStats: null, attempts: [],
  chat: [], followUps: [], chatBusy: false, loading: {}, health: { qtype_accuracy: 0.968 } };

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

/* ------------------------------------------------------------------ small building blocks */
function bars(rows, { max, lw = "34%", cls = "" } = {}) {
  max = max || Math.max(...rows.map((r) => r.v), 1);
  return `<div class="bars ${cls}" style="--lw:${lw}">` + rows.map((r) => {
    const inner = `<span class="l" title="${esc(r.l)}">${esc(r.l)}</span><span class="t"><i style="width:${Math.max(2, (100 * r.v) / max)}%;${r.c ? `background:${r.c}` : ""}"></i></span><span class="v">${esc(r.t ?? r.v)}</span>`;
    return r.ask ? `<button class="bar" data-ask="${esc(r.ask)}" title="Ask the chatbot about this">${inner}</button>` : `<div class="bar">${inner}</div>`;
  }).join("") + "</div>";
}
function mark(text, marks) {
  let html = esc(text);
  for (const m of marks || []) html = html.replace(new RegExp(`(?<![\\w>])${esc(m).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w<])`), (x) => `<mark>${x}</mark>`);
  return html;
}
const card = (title, sub, body, extra = "") => `<section class="card"><div class="head"><div><h3>${title}</h3>${sub ? `<p>${sub}</p>` : ""}</div>${extra}</div><div class="body">${body}</div></section>`;
const ring = (p, label, cls = "", color = "var(--violet)") => `<div class="ring ${cls}" style="--p:${p};--c:${color}"><div>${label}</div></div>`;

function busy(v, title, sub) {
  v.innerHTML = `<div class="card busy"><div class="busy-top"><span class="pulse"></span><div>${title}<div class="busy-sub">${sub}</div></div></div>
    ${[92, 78, 85, 60, 88, 70].map((w) => `<div class="sk" style="width:${w}%"></div>`).join("")}</div>`;
}
function fail(v, msg, retry) {
  v.innerHTML = `<div class="card state err"><div class="ico">${ICON.alert}</div><h3>That didn't work</h3><p>${esc(msg)}</p><button class="btn primary" id="retry">${ICON.redo}Try again</button></div>`;
  $("#retry").onclick = retry;
}
const head = (kicker, title, sub, actions = "") => `<header class="page-head"><div><span class="kicker">${kicker}</span><h1>${title}</h1>${sub ? `<p>${sub}</p>` : ""}</div>${actions ? `<div class="actions">${actions}</div>` : ""}</header>`;
const nextUp = (title, text, label, href) => `<div class="nextup"><div><b>${title}</b><span>${text}</span></div><a class="btn primary" href="${href}">${label} ${ICON.arrow}</a></div>`;

/* ------------------------------------------------------------------ pages and routing */
const PAGES = {
  plan: { name: "Tonight's plan", draw: drawPlan },
  summary: { name: "Summary", draw: drawSummary, needs: true },
  cards: { name: "Flashcards", draw: drawCards, needs: true },
  quiz: { name: "Practice quiz", draw: drawQuiz, needs: true },
  how: { name: "How it works", draw: drawHow },
};

/* The top bar and the phone's bottom bar show where you are and which steps are done. */
function chrome() {
  document.body.classList.toggle("has-notes", !!S.notes);
  const done = { summary: !!S.summary, cards: !!S.cards && S.cards.length > 0 && S.seen.size >= S.cards.length, quiz: S.attempts.length > 0 };
  $$("[data-route]").forEach((a) => { a.classList.toggle("active", a.dataset.route === S.route); a.classList.toggle("done", !!done[a.dataset.route]); });
}

function route() {
  let name = location.hash.replace(/^#\/?/, "") || "plan";
  if (!PAGES[name]) name = "plan";
  if (PAGES[name].needs && !S.notes) { toast("Add your notes first."); location.hash = "#/plan"; return; }
  const v = $("#view");
  S.route = name;
  document.title = S.notes || name === "how" ? `${PAGES[name].name} · LastNighter` : "LastNighter · a study buddy for the night before the exam";
  chrome();
  v.style.animation = "none"; void v.offsetHeight; v.style.animation = "";
  window.scrollTo(0, 0);
  PAGES[name].draw(v);
}
window.addEventListener("hashchange", route);
const go = (name) => { if (location.hash === "#/" + name) route(); else location.hash = "#/" + name; };

function resetNotes() {
  Object.assign(S, { session: null, text: "", title: "", notes: null, file: null, src: "file", summary: null, cards: null, seen: new Set(),
    quiz: null, lastStats: null, attempts: [], chat: [], followUps: [] });
  closeChat(); go("plan");
}

/* night / day */
function paintTheme() { $("#theme").innerHTML = document.documentElement.dataset.theme === "day" ? ICON.moon : ICON.sun; }
$("#theme").onclick = () => {
  const t = document.documentElement.dataset.theme === "day" ? "night" : "day";
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("ln-theme", t); } catch (_) {}
  paintTheme();
};
paintTheme();

document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-ask]");
  if (a) openChat(a.dataset.ask);
});

/* ------------------------------------------------------------------ welcome: add your notes */
function drawWelcome(v) {
  v.innerHTML = `
    <section class="hero">
      <span class="eyebrow"><i></i>Too many notes, too little time?</span>
      <h1>Your study buddy for <em>the night before the exam.</em></h1>
      <p class="lede">Reading everything again is slow. Drop in your notes and get a short summary, flashcards and a practice quiz. Then ask anything, and get answers from your notes only.</p>
      <div class="loader">
        <div class="seg" role="tablist"><button data-src="file" class="active">Upload a file</button><button data-src="text">Paste text</button></div>
        <label class="drop" id="drop" data-pane="file">
          <input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden>
          <span class="drop-ico">${ICON.upload}</span>
          <span class="drop-main" id="drop-main"><b>Choose your notes</b> or drag the file here</span>
          <span class="drop-sub" id="drop-sub">PDF, Word, .txt or .md · up to 15 MB</span>
        </label>
        <textarea id="text" data-pane="text" hidden placeholder="Paste your notes here (at least a paragraph)…"></textarea>
        <div class="form-msg" id="form-msg" hidden></div>
        <div class="loader-foot">
          <div class="examples">No notes with you? Try <button class="chip" data-ex="heart"><span>🫀</span>The human heart</button><button class="chip" data-ex="photosynthesis"><span>🌿</span>Photosynthesis</button></div>
          <button class="btn primary lg" id="analyse">Make my study plan ${ICON.arrow}</button>
        </div>
      </div>
      <div class="tonight">
        <div><span>1</span><h3>Skim</h3><p>A short summary of your notes and the 3 things you must remember.</p></div>
        <div><span>2</span><h3>Memorise and test</h3><p>Flashcards for the key terms, then a quiz. Every question is checked against your notes before you see it.</p></div>
        <div><span>3</span><h3>Ask</h3><p>A chatbot that answers from your notes and shows the exact sentences. If your notes don't cover it, it says so.</p></div>
      </div>
    </section>`;

  const setSrc = (src) => {
    S.src = src;
    $$(".seg button").forEach((b) => b.classList.toggle("active", b.dataset.src === src));
    $$("[data-pane]").forEach((p) => (p.hidden = p.dataset.pane !== src));
    if (src === "text") $("#text").focus();
  };
  const pick = (f) => {
    if (!f) return;
    S.file = f;
    $("#drop").classList.add("has");
    $("#drop-main").innerHTML = `<b>${esc(f.name)}</b>`;
    $("#drop-sub").textContent = `${(f.size / 1024).toFixed(0)} KB · click to choose a different file`;
    $("#form-msg").hidden = true;
  };
  $$(".seg button").forEach((b) => (b.onclick = () => setSrc(b.dataset.src)));
  $("#file").onchange = (e) => pick(e.target.files[0]);
  const drop = $("#drop");
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => pick(e.dataTransfer.files[0]));
  $("#analyse").onclick = analyse;
  $$("[data-ex]").forEach((b) => (b.onclick = async () => {
    try {
      const d = await api("/api/example/" + b.dataset.ex);
      setSrc("text"); $("#text").value = d.text; analyse();
    } catch (e) { toast(e.message, true); }
  }));
}

async function analyse() {
  const msg = $("#form-msg"), btn = $("#analyse");
  const say = (t) => { msg.textContent = t; msg.hidden = false; };
  const fd = new FormData();
  let title = "My notes";
  if (S.src === "file") {
    if (!S.file) return say("Choose a file first, or switch to “Paste text”.");
    fd.append("file", S.file);
    title = S.file.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ");
  } else {
    const text = $("#text").value.trim();
    if (text.split(/\s+/).length < 60) return say("Please paste at least a paragraph of notes (60+ words).");
    fd.append("text", text);
    title = (text.match(/^#\s+(.+)$/m) || [])[1] || "My notes";
  }
  msg.hidden = true; btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span>Reading your notes…';
  try {
    const d = await api("/api/load", fd, { form: true });
    Object.assign(S, { session: d.session, text: d.text, title: title.trim().slice(0, 60), notes: d, summary: null, cards: null, seen: new Set(),
      quiz: null, lastStats: null, attempts: [], chat: [], followUps: [] });
    if (d.trimmed) toast("Long notes: I used the first 12,000 words.");
    go("plan");
  } catch (e) {
    say(e.message); btn.disabled = false; btn.innerHTML = `Make my study plan ${ICON.arrow}`;
  }
}

/* ------------------------------------------------------------------ tonight's plan */
function tally(key) {
  const m = new Map();
  for (const a of S.attempts) for (const it of a.items) {
    const k = it[key] || "General";
    const r = m.get(k) || { l: k, right: 0, total: 0 };
    r.total++; if (it.verdict === "correct") r.right++;
    m.set(k, r);
  }
  return [...m.values()].map((r) => ({ ...r, p: pct(r.right, r.total) }));
}
const best = () => (S.attempts.length ? Math.max(...S.attempts.map((a) => pct(a.right, a.total))) : null);


function drawPlan(v) {
  if (!S.notes) return drawWelcome(v);
  const n = S.notes, b = best(), asked = S.chat.filter((m) => m.role === "user").length;
  const weak = tally("topic").filter((t) => t.p < 70).sort((a, z) => a.p - z.p)[0];
  const nCards = S.cards ? S.cards.length : Math.min(n.term_count, 14);
  const mins = { summary: Math.max(2, Math.min(6, Math.round(n.words / 400))), cards: Math.max(3, Math.round(nCards * 0.4)), quiz: 8, ask: 5 };
  const total = mins.summary + mins.cards + mins.quiz + mins.ask;
  const steps = [
    { h: "Skim the summary", t: mins.summary, done: !!S.summary, href: "#/summary", b: S.summary ? "Read again" : "Read it",
      p: S.summary ? `${plural(S.summary.sections.length, "short section")} and the ${S.summary.remember.length} things you must remember.` : "A short version of your notes, plus the 3 things you must remember." },
    { h: "Memorise the key terms", t: mins.cards, done: !!S.cards && S.cards.length > 0 && S.seen.size >= S.cards.length, href: "#/cards", b: !S.seen.size ? "Open flashcards" : S.cards && S.seen.size >= S.cards.length ? "Review cards" : "Keep going",
      p: S.cards ? `${plural(S.cards.length, "flashcard")} from your notes. You have flipped ${S.seen.size}.` : "Flashcards made from the key terms in your notes. Tap a card to flip it." },
    { h: "Test yourself", t: mins.quiz, done: S.attempts.length > 0, href: "#/quiz", b: S.attempts.length ? "Take another quiz" : "Start the quiz",
      p: S.attempts.length ? `Your best score is ${b}% over ${plural(S.attempts.length, "quiz")}.` : "A practice quiz. Every question is checked against your notes before you see it." },
    weak ? { h: `Fix your weak spot: ${weak.l}`, t: mins.ask, done: false, b: "Explain it to me", ask: `Explain ${weak.l} simply, then ask me one question about it.`,
        p: `You got ${weak.right} of ${weak.total} right on this topic. I'll explain it from your notes.` }
      : { h: "Ask what you're unsure about", t: mins.ask, done: asked > 0, b: "Ask your notes", ask: "",
        p: S.attempts.length ? "No weak topics in your quiz. Ask anything you're still not sure about." : "I answer from your notes only, and I tell you when they don't cover something." },
  ];
  const next = steps.findIndex((s) => !s.done), doneCount = steps.filter((s) => s.done).length;
  const totalWords = n.topics.reduce((a, t) => a + t.words, 0) || 1;

  v.innerHTML = `
    ${head("Tonight's plan", esc(S.title), `${fmt(n.words)} words of notes · about ${total} minutes to get exam-ready`,
      `<div class="meter"><span class="segs">${steps.map((s) => `<i class="${s.done ? "on" : ""}"></i>`).join("")}</span>${doneCount} of 4 done</div>
       <button class="btn ghost" id="new-notes">Use different notes</button>`)}
    <div class="plan-grid">
      <div class="stack"><ol class="path">${steps.map((s, i) => `<li class="stepcard ${s.done ? "done" : i === next ? "next" : ""}">
        <span class="bullet">${s.done ? "✓" : i + 1}</span>
        <div><h3>${esc(s.h)}<span class="time">${s.t} min</span></h3><p>${esc(s.p)}</p></div>
        ${s.href ? `<a class="btn ${i === next ? "primary" : "ghost"}" href="${s.href}">${s.b}</a>` : `<button class="btn ${i === next ? "primary" : "ghost"}" data-ask="${esc(s.ask)}">${s.b}</button>`}
      </li>`).join("")}</ol>
        ${n.facts.length ? card("Numbers to remember", "Pulled straight from your notes.", n.facts.map((f) => `<div class="fact">${mark(f.text, f.marks)}</div>`).join("")) : ""}
      </div>
      <aside class="stack">
        ${card("What's in your notes", "Tap a topic and I'll explain it.", n.topics.map((t) => `<button class="topic" data-ask="${esc(`Give me a short summary of “${t.title}”.`)}"><span>${esc(t.title)}</span><span class="meta">${Math.round((100 * t.words) / totalWords)}%</span></button>`).join(""))}
        ${card("Words to know", "Tap one if you're not sure what it means.", `<div class="stackrow">${n.terms.slice(0, 12).map((t) => `<button class="chip" data-ask="${esc(`Explain “${t.term}” using my notes.`)}">${esc(t.term)}</button>`).join("")}</div>`)}
      </aside>
    </div>
    ${S.attempts.length ? progressHtml() : ""}`;
  $("#new-notes").onclick = resetNotes;
}

/* Shown on the plan once there is a quiz result: what you know and what to revise. */
function progressHtml() {
  const all = S.attempts.flatMap((a) => a.items);
  const types = tally("type").sort((a, b) => b.total - a.total), topics = tally("topic").sort((a, b) => a.p - b.p);
  const missed = [...new Map([...all].reverse().filter((x) => x.verdict !== "correct").map((x) => [x.question, x])).values()].slice(0, 4);
  const row = (r) => ({ l: r.l, v: Math.max(r.p, 2), t: `${r.right}/${r.total}`, c: COLOR[level(r.p)] });
  return `<h2 class="h2" id="progress">How you're doing</h2><p>From ${plural(S.attempts.length, "quiz")} and ${plural(all.length, "question")}. Weakest topics come first.</p>
    <div class="grid g-main">
      <div class="stack">
        ${card("By topic", "Tap a topic to revise it with the chatbot.", bars(topics.map((r) => ({ ...row(r), ask: `Explain ${r.l} simply, then ask me one question about it.` })), { max: 100, lw: "42%" }))}
        ${card("By kind of question", "", bars(types.map(row), { max: 100, lw: "42%" }))}
      </div>
      <div class="stack">
        ${card("Your quizzes", "", `<div class="gauges">${S.attempts.slice(-3).map((a, i, arr) => { const p = pct(a.right, a.total); return `<div class="gauge">${ring(p, `${p}%`, "", COLOR[level(p)])}<span>Quiz ${S.attempts.length - arr.length + i + 1}</span></div>`; }).join("")}</div>`)}
        ${card("Questions you missed", missed.length ? "" : "None so far. Nice work.", missed.map((x) => `<div class="rv no"><div class="rq">${esc(x.question)}</div><div class="ra">Answer: <b>${esc(x.answer)}</b></div>
          <button class="askit" data-ask="${esc(`I got this wrong: “${x.question}” Explain the right answer simply.`)}">${ICON.chat}Explain this</button></div>`).join(""))}
      </div>
    </div>`;
}

/* ------------------------------------------------------------------ step 1: summary */
async function load(key, path) {
  if (S[key]) return;
  if (!S.loading[key]) {
    S.loading[key] = api(path, { session: S.session }).then((d) => { S[key] = key === "cards" ? d.cards : d; }).finally(() => { S.loading[key] = null; });
  }
  await S.loading[key];
}

async function drawSummary(v) {
  if (!S.summary) {
    busy(v, "Writing your summary…", "I'm reading your notes and keeping only what is in them.");
    try { await load("summary", "/api/summary"); } catch (e) { if (S.route === "summary") fail(v, e.message, () => drawSummary(v)); return; }
    chrome();
    if (S.route !== "summary") return;
  }
  const d = S.summary;
  v.innerHTML = `
    ${head("Step 1", "Summary", "Written only from your notes.", `<button class="btn ghost" id="copy">${ICON.copy}Copy</button><button class="btn ghost" id="redo">${ICON.redo}Rewrite</button>`)}
    ${d.remember.length ? `<div class="card remember"><h3>If you only remember ${d.remember.length} things</h3><ol>${d.remember.map((r) => `<li>${esc(r)}</li>`).join("")}</ol></div>` : ""}
    <div class="sections">${d.sections.map((s) => `<article class="card section"><h3>${esc(s.title)}</h3>
      <ul>${s.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
      <button class="askit" data-ask="${esc(`Explain “${s.title}” in more detail.`)}">${ICON.chat}I don't get this part</button></article>`).join("")}</div>
    ${nextUp("Done reading?", "Next, lock in the key terms.", "Go to flashcards", "#/cards")}`;
  $("#copy").onclick = async () => {
    const text = (d.remember.length ? "Remember:\n" + d.remember.map((r, i) => `${i + 1}. ${r}`).join("\n") + "\n\n" : "")
      + d.sections.map((s) => s.title + "\n" + s.bullets.map((b) => "- " + b).join("\n")).join("\n\n");
    try { await navigator.clipboard.writeText(text); toast("Summary copied."); } catch (_) { toast("Couldn't copy. Select the text instead.", true); }
  };
  $("#redo").onclick = () => { S.summary = null; drawSummary(v); };
}

/* ------------------------------------------------------------------ step 2: flashcards */
const cardKind = (how) => (/^Abbrev/.test(how) ? "Abbreviation" : /^Defin/.test(how) ? "Definition in your notes" : "Key term");

async function drawCards(v) {
  if (!S.cards) {
    busy(v, "Making your flashcards…", "Finding the key terms in your notes and writing one card for each.");
    try { await load("cards", "/api/flashcards"); } catch (e) { if (S.route === "cards") fail(v, e.message, () => drawCards(v)); return; }
    if (S.route !== "cards") return;
  }
  const cards = S.cards;
  if (!cards.length) { v.innerHTML = `<div class="card state"><div class="ico">${ICON.alert}</div><h3>No flashcards for these notes</h3><p>I couldn't find clear key terms. Try longer notes.</p></div>`; return; }
  v.innerHTML = `
    ${head("Step 2", "Flashcards", `<span id="seen"></span>`, `<button class="btn ghost" id="shuffle">${ICON.shuffle}Shuffle</button><button class="btn ghost" id="csv">${ICON.download}Download</button>`)}
    <div class="deck">${cards.map((c, i) => `<div class="flip ${S.seen.has(c.front) ? "seen" : ""}" data-i="${i}" role="button" tabindex="0" aria-label="Flashcard: ${esc(c.front)}">
      <div class="face front"><span class="lab">Question</span><div class="q">${esc(c.front)}</div><span class="origin">${cardKind(c.how)}</span></div>
      <div class="face back"><span class="lab">Answer</span><div class="a">${esc(c.back)}</div><span class="origin">tap to flip back</span></div></div>`).join("")}</div>
    ${nextUp("Think you know them?", "Next, find out with a quiz.", "Go to the quiz", "#/quiz")}`;
  const count = () => { $("#seen").textContent = `${cards.length} cards. Tap one to see the answer. ${S.seen.size} flipped so far.`; chrome(); };
  count();
  $$(".flip").forEach((f) => {
    const flip = () => { f.classList.toggle("on"); f.classList.add("seen"); S.seen.add(cards[+f.dataset.i].front); count(); };
    f.onclick = flip;
    f.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } };
  });
  $("#shuffle").onclick = () => { for (let i = cards.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [cards[i], cards[j]] = [cards[j], cards[i]]; } drawCards(v); };
  $("#csv").onclick = () => {
    const cell = (s) => '"' + String(s).replace(/"/g, '""') + '"';
    const csv = "Front,Back\n" + cards.map((c) => cell(c.front) + "," + cell(c.back)).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "lastnighter-flashcards.csv"; a.click(); URL.revokeObjectURL(a.href);
  };
}

/* ------------------------------------------------------------------ step 3: quiz */
function drawQuiz(v) {
  if (S.quiz && S.quiz.finished) return drawScore(v);
  if (S.quiz) return drawQuestion(v);
  v.innerHTML = `${head("Step 3", "Practice quiz", "Testing yourself is one of the best ways to remember.")}
    <div class="quiz-wrap"><div class="card quiz-setup">
    <h2>Ready when you are</h2>
    <p>I write more questions than you need, then check each one against your notes. Any question that fails the check is thrown away.</p>
    <div class="count">${[6, 8, 10].map((k) => `<button data-n="${k}" class="${S.qn === k ? "active" : ""}">${k} questions</button>`).join("")}</div>
    <div><button class="btn primary lg" id="start">Start the quiz ${ICON.arrow}</button></div>
    <div class="checks"><span>${ICON.check}The answer is in your notes</span><span>${ICON.check}Only one option is right</span><span>${ICON.check}No repeated questions</span></div>
  </div></div>`;
  $$(".count button").forEach((b) => (b.onclick = () => { S.qn = +b.dataset.n; $$(".count button").forEach((x) => x.classList.toggle("active", x === b)); }));
  $("#start").onclick = () => runQuiz(v);
}

async function runQuiz(v) {
  busy(v, "Writing and checking your quiz…", "Writing extra questions, checking each one against your notes, and dropping any that fail.");
  try {
    const d = await api("/api/quiz", { session: S.session, n: S.qn });
    S.quiz = { items: d.items, stats: d.stats, seconds: d.seconds, i: 0, answers: [], finished: false };
    S.lastStats = { ...d.stats, final: d.items.length, blanks: d.items.filter((x) => !x.options).length, seconds: d.seconds };
  } catch (e) { if (S.route === "quiz") fail(v, e.message, () => runQuiz(v)); return; }
  if (S.route === "quiz") drawQuestion(v);
}

function quizAside(Q) {
  const done = Q.answers.filter(Boolean), right = done.filter((a) => a.verdict === "correct").length, st = Q.stats;
  return `<aside class="stack" id="qaside">
    ${card("Your progress", `${right} right out of ${done.length} answered`, `<div class="dots">${Q.items.map((_, i) => {
      const a = Q.answers[i], c = a ? (a.verdict === "correct" ? "ok" : a.verdict === "skipped" ? "skip" : "no") : i === Q.i ? "now" : "";
      return `<span class="dot ${c}">${i + 1}</span>`; }).join("")}</div>`)}
    <div class="card body trust" style="padding-top:16px">${ICON.check}<span>I wrote ${st.written} questions and threw away ${st.written - st.kept} that failed a check against your notes. <a href="#/how">How are they checked?</a></span></div>
  </aside>`;
}

function drawQuestion(v) {
  const Q = S.quiz, it = Q.items[Q.i], total = Q.items.length, blank = !it.options;
  v.innerHTML = `<div class="split2"><div class="card qcard">
    <div class="qtop"><span>Question ${Q.i + 1} of ${total}</span><span class="tags">${it.topic ? `<span class="tag grey">${esc(it.topic)}</span>` : ""}<span class="tag violet">${esc(it.type)}</span></span></div>
    <div class="progress"><i style="width:${(100 * Q.i) / total}%"></i></div>
    <div class="qtext">${esc(it.question)}</div>
    ${blank ? `<form class="blank" id="blank"><input id="ans" placeholder="Type the missing word or phrase" autocomplete="off"><button class="btn primary">Check</button></form>`
      : `<div class="opts">${it.options.map((o, k) => `<button class="opt" data-k="${k}"><span class="l">${"ABCD"[k]}</span><span>${esc(o)}</span></button>`).join("")}</div>`}
    <div id="fb"></div>
    <div class="qnav"><button class="btn ghost" id="skip">Skip</button><button class="btn primary" id="next" hidden>${Q.i + 1 === total ? "See my score" : "Next question"} ${ICON.arrow}</button></div>
  </div>${quizAside(Q)}</div>`;

  const forward = () => { Q.i++; if (Q.i >= total) finishQuiz(); if (S.route === "quiz") drawQuiz(v); };
  const finish = (verdict, given) => {
    Q.answers[Q.i] = { verdict, given };
    const m = { correct: ["good", "Correct!"], almost: ["mid", "Almost. Check the spelling."], wrong: ["bad", "Not quite."] }[verdict];
    $("#fb").innerHTML = `<div class="fb ${m[0]}"><div class="fb-head"><b>${m[1]}</b> The answer is <b>${esc(it.answer)}</b>.</div>
      ${it.why ? `<div class="fb-row klp"><span class="k">Remember this</span>${esc(it.why)}</div>` : ""}
      ${it.explanation ? `<div class="fb-row"><span class="k">From your notes</span>“${esc(it.explanation)}”</div>` : ""}
      ${verdict === "correct" ? "" : `<div class="fb-row"><button class="askit" style="margin:0" data-ask="${esc(`I got this wrong: “${it.question}” Explain the right answer simply.`)}">${ICON.chat}Explain this to me</button></div>`}</div>`;
    $("#skip").hidden = true; $("#next").hidden = false; $("#next").focus();
    $("#qaside").outerHTML = quizAside(Q);
  };
  if (blank) {
    $("#ans").focus();
    $("#blank").onsubmit = async (e) => {
      e.preventDefault();
      const given = $("#ans").value.trim();
      if (!given) return;
      $("#ans").disabled = true; $("#blank button").disabled = true;
      let verdict = given.toLowerCase() === it.answer.toLowerCase() ? "correct" : "wrong";
      try { verdict = (await api("/api/grade", { given, answer: it.answer })).verdict; } catch (_) {}
      finish(verdict, given);
    };
  } else {
    $$(".opt").forEach((b) => (b.onclick = () => {
      const pick = it.options[+b.dataset.k];
      $$(".opt").forEach((x) => {
        x.disabled = true;
        const o = it.options[+x.dataset.k];
        x.classList.add(o === it.answer ? "right" : x === b ? "wrong" : "dim");
      });
      finish(pick === it.answer ? "correct" : "wrong", pick);
    }));
  }
  $("#skip").onclick = () => { Q.answers[Q.i] = { verdict: "skipped" }; forward(); };
  $("#next").onclick = forward;
}

function finishQuiz() {
  const Q = S.quiz;
  Q.finished = true;
  const items = Q.items.map((it, i) => ({ type: it.type, topic: it.topic, question: it.question, answer: it.answer, why: it.why,
    verdict: (Q.answers[i] || {}).verdict || "skipped", given: (Q.answers[i] || {}).given }));
  S.attempts.push({ total: items.length, right: items.filter((x) => x.verdict === "correct").length, items });
  chrome();
}

function drawScore(v) {
  const a = S.attempts[S.attempts.length - 1], p = pct(a.right, a.total), lv = level(p);
  const line = p >= 80 ? "You know these notes." : p >= 50 ? "Good start. A few things to revise." : "Not there yet, and that's fine.";
  const missed = a.items.filter((x) => x.verdict !== "correct");
  v.innerHTML = `<div class="quiz-wrap"><div class="card score">
    ${ring(p, `${p}%<small>${a.right} of ${a.total}</small>`, "big", COLOR[lv])}
    <h2>${line}</h2><p>${missed.length ? "Your plan now shows which topics to revise." : "Nothing missed. Your plan is up to date."}</p>
    <div class="row"><a class="btn primary" href="#/plan">See what to revise ${ICON.arrow}</a><button class="btn ghost" id="again">${ICON.redo}New quiz</button></div>
    <div class="review">${a.items.map((x, i) => `<div class="rv ${x.verdict === "correct" ? "ok" : x.verdict === "skipped" ? "" : "no"}"><div class="rq">${i + 1}. ${esc(x.question)}</div>
      <div class="ra">Answer: <b>${esc(x.answer)}</b>${x.given && x.verdict !== "correct" ? ` · you said “${esc(x.given)}”` : x.verdict === "skipped" ? " · skipped" : ""}</div>
      ${x.why ? `<div class="why">${esc(x.why)}</div>` : ""}
      ${x.verdict === "correct" ? "" : `<button class="askit" data-ask="${esc(`I got this wrong: “${x.question}” Explain the right answer simply.`)}">${ICON.chat}Explain this</button>`}</div>`).join("")}</div>
  </div></div>`;
  $("#again").onclick = () => { S.quiz = null; drawQuiz(v); };
}

/* ------------------------------------------------------------------ the chatbot (opens from any page) */
function fmtAnswer(text, sources) {
  const has = new Set((sources || []).map((s) => s.n));
  const cite = (s) => s.replace(/\s*\[(\d+)\]/g, (_, n) => (has.has(+n) ? `<button class="cite" data-n="${n}" title="Show source ${n}">${n}</button>` : ""));
  const lines = esc(text).split(/\n+/).map((l) => l.trim()).filter(Boolean);
  let html = "", list = [];
  const flush = () => { if (list.length) { html += `<ul>${list.map((l) => `<li>${cite(l)}</li>`).join("")}</ul>`; list = []; } };
  for (const l of lines) {
    if (/^[-•*]\s+/.test(l)) list.push(l.replace(/^[-•*]\s+/, ""));
    else { flush(); html += `<p>${cite(l)}</p>`; }
  }
  flush();
  return html;
}

function msgHtml(m) {
  if (m.role === "user") return `<div class="msg me"><div class="bubble">${esc(m.text)}</div></div>`;
  const body = m.typing ? `<span class="typing"><i></i><i></i><i></i></span>` : `
    ${fmtAnswer(m.answer, m.sources)}
    ${m.changed ? `<div class="note">I read your message as “${esc(m.fixed)}” (spelling fixed).</div>` : ""}
    ${!m.in_notes && !m.plain ? `<div class="note warn">Not in your notes, so this is general knowledge.</div>` : ""}
    ${m.sources && m.sources.length ? `<div class="srcs"><span class="k">From your notes</span>${m.sources.map((s) => `<div class="srcx" data-n="${s.n}"><span class="n">${s.n}</span><span>${esc(s.text)}${s.topic ? ` <em>· ${esc(s.topic)}</em>` : ""}</span></div>`).join("")}</div>` : ""}`;
  return `<div class="msg bot"><div class="bubble">${body}</div></div>`;
}

function starters() {
  const t = S.notes.terms.map((x) => x.term), topic = S.notes.topics[Math.min(1, S.notes.topics.length - 1)];
  return [t[0] && `What is ${t[0]}?`, topic && `Summarise “${topic.title}” in 3 points`, "What should I remember most?", "Quiz me with one question"].filter(Boolean);
}

function paintChat() {
  const box = $("#chat");
  const hello = { role: "bot", plain: true, in_notes: true, sources: [],
    answer: `Hi! I've read your notes on “${S.title}”.\nAsk me anything about them. I answer from your notes only and show you the sentences I used.` };
  const chips = S.chatBusy ? [] : S.chat.length ? S.followUps : starters();
  box.innerHTML = [hello, ...S.chat].map(msgHtml).join("") + (S.chatBusy ? msgHtml({ role: "bot", typing: true }) : "")
    + (chips.length ? `<div class="follow">${chips.map((c) => `<button class="chip" data-say="${esc(c)}">${esc(c)}</button>`).join("")}</div>` : "");
  $("#say").disabled = S.chatBusy; $("#send").disabled = S.chatBusy;
  box.scrollTop = box.scrollHeight;
}

async function sendChat(q) {
  q = String(q || "").trim();
  if (!q || S.chatBusy) return;
  const history = S.chat.filter((m) => !m.failed).slice(-8).map((m) => (m.role === "user" ? { role: "user", content: m.text } : { role: "assistant", content: m.answer }));
  S.chat.push({ role: "user", text: q });
  S.chatBusy = true; S.followUps = [];
  paintChat();
  try {
    const d = await api("/api/chat", { session: S.session, question: q, history });
    S.chat.push({ role: "bot", ...d });
    S.followUps = d.follow_ups || [];
  } catch (e) {
    S.chat.push({ role: "bot", answer: e.message, sources: [], plain: true, in_notes: true, failed: true });
  }
  S.chatBusy = false;
  paintChat();
  if (window.innerWidth > 860) $("#say").focus();
}

function openChat(q) {
  if (!S.notes) return toast("Add your notes first.");
  $("#chatbox").classList.add("open"); document.body.classList.add("chat-open");
  paintChat();
  if (q) sendChat(q); else if (window.innerWidth > 860) $("#say").focus();
}
function closeChat() {
  if (!$("#chatbox").classList.contains("open")) return;
  $("#chatbox").classList.remove("open"); document.body.classList.remove("chat-open");
  if (S.route === "plan" && S.notes) drawPlan($("#view"));          // the plan's last step depends on what you asked
}
$("#ask-open").onclick = () => openChat();
$("#tab-ask").onclick = () => openChat();
$("#chat-close").onclick = closeChat;
$("#scrim").onclick = closeChat;
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeChat(); });
$("#new-chat").onclick = () => { if (S.chatBusy) return; S.chat = []; S.followUps = []; paintChat(); };
$("#ask").onsubmit = (e) => { e.preventDefault(); const q = $("#say").value; $("#say").value = ""; sendChat(q); };
$("#chat").onclick = (e) => {
  const say = e.target.closest("[data-say]"), c = e.target.closest(".cite");
  if (say) return sendChat(say.dataset.say);
  if (c) {
    const src = $(`.srcx[data-n="${c.dataset.n}"]`, c.closest(".bubble"));
    if (src) { src.classList.add("hl"); src.scrollIntoView({ block: "nearest", behavior: "smooth" }); setTimeout(() => src.classList.remove("hl"), 1600); }
  }
};

/* ------------------------------------------------------------------ how it works (numbers from our notebook) */
const R = {
  qtype: [["DistilBERT (fine-tuned)", 97.4, "t"], ["GRU", 89.2, "r"], ["Logistic regression + TF-IDF", 88.4, "c"], ["LSTM", 88.2, "r"], ["Logistic regression + BoW", 88.2, "c"],
    ["RNN", 85.8, "r"], ["Naive Bayes + TF-IDF", 85.4, "c"], ["Naive Bayes + BoW", 85.0, "c"], ["LR + averaged Word2Vec (ours)", 78.6, "c"], ["LR + averaged GloVe", 73.2, "c"]],
  qa: [["FLAN-T5 alone<br>(no retrieval)", 1.5, 4.8], ["FLAN-T5<br>+ RAG", 44.0, 50.1], ["Qwen2.5-1.5B<br>+ RAG", 53.5, 64.3]],
  hit: [["TF-IDF (sparse)", 71, 81.5], ["MiniLM (dense)", 70, 84]],
  rouge: [["FLAN-T5-base (prompted)", 0.398], ["Qwen2.5-1.5B (prompted)", 0.316], ["Seq2seq + attention (ours)", 0.245]],
  ppl: [["Witten-Bell", 109, 80], ["Kneser-Ney", 140, 149], ["Lidstone (add-0.1)", 242, 610], ["Laplace (add-1)", 498, 1149]],
};
const KIND = { t: "var(--violet)", r: "var(--moon-text)", c: "var(--grey)" };


function drawHow(v) {
  const n = S.notes, q = S.lastStats, asked = S.chat.filter((m) => m.role === "user").length;
  const live = (t) => `<span class="live ${t ? "" : "off"}">${t || "add notes to see"}</span>`;
  const node = (cls, step, h, p, pill) => `<div class="node ${cls}"><span class="step-k">${step}</span><h4>${h}</h4><p>${p}</p>${pill ?? ""}</div>`;
  const vb = (groups, max, unit = "") => `<div class="vbars">${groups.map((g) => `<div class="vgroup"><div class="vbar" data-v="${g[1]}${unit}" style="height:${(100 * g[1]) / max}%;--c:var(--moon-text)"></div><div class="vbar" data-v="${g[2]}${unit}" style="height:${(100 * g[2]) / max}%;--c:var(--violet)"></div></div>`).join("")}</div>
    <div class="vlabels">${groups.map((g) => `<span>${g[0]}</span>`).join("")}</div>`;
  const acc = (S.health.qtype_accuracy * 100).toFixed(1);

  v.innerHTML = `
    ${head("Under the hood", "How LastNighter works", "For the curious: what happens to your notes, and how each model scored in testing.", `<a class="btn ghost" href="${GITHUB}" target="_blank" rel="noopener">${ICON.code}Code and notebook</a>`)}

    <div class="lane-title">What happens to your notes ${n ? `(live numbers from “${esc(S.title)}”)` : ""}</div>
    <div class="flow">
      ${node("data", "Step 1", "Read", "A PDF, Word or text file is read and cleaned.", live(n && `${fmt(n.words)} words`))}
      ${node("data", "Step 2", "Split", "spaCy splits sentences. They are grouped into 180-word chunks for search.", live(n && `${n.sentences} sentences · ${n.chunks} chunks`))}
      ${node("classic", "Step 3", "Find key terms", "Noun phrases and names, ranked by how rare they are in general English (IDF).", live(n && `${n.term_count} key terms`))}
      ${node("llm", "Step 4", "Write, then check", "An open-source LLM writes. Rules, a second answer check and DistilBERT filter what it wrote.", live(n && (q ? `${q.written} written → ${q.kept} kept` : "take a quiz to see")))}
      ${node("llm", "Step 5", "Answer from notes", "Spell check, MiniLM sentence search, then the LLM answers with citations.", live(n && `${plural(asked, "question")} asked`))}
    </div>

    <div class="grid g-main mt">
      ${card("Every quiz question is checked", q ? `From your last quiz, built in ${q.seconds} s.` : "How many AI-written questions survive each check.",
        q ? bars([
            { l: "Written by the LLM", v: q.written },
            { l: "Passed the rules", v: q.passed_rules },
            { l: "Passed the answer check", v: q.passed_check },
            { l: "Kept after removing repeats", v: q.kept, c: "var(--good)" },
            { l: "Fill-in-the-blanks added (spaCy)", v: q.blanks, c: "var(--teal)" },
          ], { max: q.written, lw: "46%" })
          + `<div class="takeaway"><b>${q.written - q.kept} of ${q.written}</b> AI-written questions were thrown away before the quiz. The answer check asks the model the question again using only the matching sentences, and keeps the question only if both answers agree.</div>`
          : `<p class="meta" style="margin-bottom:14px">Take a quiz and this chart fills in with the real counts for your notes.</p><a class="btn soft" href="${n ? "#/quiz" : "#/plan"}">${n ? "Take a quiz" : "Add notes first"} ${ICON.arrow}</a>`)}
      ${card("What runs where", "Small models run inside the app. Only writing goes to the LLM.", `
        <div class="sub">Inside the app (CPU only, under 400 MB)</div>
        <div class="stackrow"><span class="tech"><b>spaCy</b> sentences, noun phrases, names</span><span class="tech"><b>DistilBERT</b> question type · ${acc}%</span><span class="tech"><b>MiniLM</b> sentence search</span><span class="tech"><b>Edit distance</b> spell check</span><span class="tech"><b>ONNX int8</b> 4× smaller models</span></div>
        <div class="sub">Through the Groq API</div>
        <div class="stackrow"><span class="tech"><b>Open-source LLM</b> summary, cards, quiz, chat</span></div>
        <div class="sub">Server and page</div>
        <div class="stackrow"><span class="tech"><b>FastAPI</b></span><span class="tech"><b>Docker</b></span><span class="tech"><b>HTML, CSS, JavaScript</b> no framework</span></div>`)}
    </div>

    <h2 class="h2">How the models scored</h2><p>Each part was trained or tested on a public dataset (SQuAD, TREC, SciQ) in the project notebook.</p>
    <div class="grid g3">
      <div class="metric"><b>97.4<em>%</em></b><span>Question-type accuracy of the fine-tuned DistilBERT on the TREC test set. The small int8 copy in this app scores ${acc}%.</span></div>
      <div class="metric"><b>4.8 <em>→</em> 64.3</b><span>Answer F1 on SQuAD, without search and then with search (RAG) and a better writer model.</span></div>
      <div class="metric"><b>84<em>%</em></b><span>How often MiniLM search puts the right paragraph in its top 3 results.</span></div>
    </div>
    <div class="grid g-main mt">
      ${card("Classifying the question type", "Accuracy on the TREC test set (500 questions, 6 types).",
        `<div class="legend"><span style="--c:var(--violet)">Transformer</span><span style="--c:var(--moon-text)">RNN family</span><span style="--c:var(--grey)">Classical</span></div>`
        + bars(R.qtype.map(([l, a, k]) => ({ l, v: a, t: a.toFixed(1) + "%", c: KIND[k] })), { max: 100, lw: "44%" })
        + `<div class="takeaway"><b>Fine-tuning won clearly:</b> DistilBERT beat the best RNN (GRU) by 8 points and the best classical model by 9.</div>`)}
      <div class="stack">
        ${card("Where RAG answers went wrong", "200 questions, FLAN-T5 + search.",
          `<div class="splitbar"><i style="flex:100;--c:var(--good)">100</i><i style="flex:68;--c:var(--warn)">68</i><i style="flex:32;--c:var(--bad)">32</i></div>
           <div class="legend"><span style="--c:var(--good)">Correct</span><span style="--c:var(--warn)">Writer got it wrong</span><span style="--c:var(--bad)">Search missed it</span></div>
           <div class="takeaway">Two thirds of the mistakes came from the <b>writer model</b>, not from search. That is why the app uses a stronger LLM to write and keeps MiniLM for search.</div>`)}
        ${card("Writing quiz questions", "ROUGE-L against human-written questions (higher is better).",
          bars(R.rouge.map(([l, s]) => ({ l, v: s, t: s.toFixed(3), c: "var(--good)" })), { max: 0.5, lw: "52%" }))}
      </div>
    </div>
    <div class="grid g2 mt">
      ${card("Answering from notes", "SQuAD, scores out of 100.",
        `<div class="legend"><span style="--c:var(--moon-text)">Exact match</span><span style="--c:var(--violet)">F1</span></div>` + vb(R.qa, 100)
        + `<div class="takeaway">Same model, <b>10× better</b> once it can search the notes first (F1 4.8 → 50.1).</div>`)}
      ${card("Finding the right paragraph", "Share of questions where the right paragraph is the top result, or in the top 3.",
        `<div class="legend"><span style="--c:var(--moon-text)">Top 1</span><span style="--c:var(--violet)">Top 3</span></div>` + vb(R.hit, 100, "%")
        + `<div class="takeaway">MiniLM is best on top 3 (<b>84%</b>), which is what the chatbot reads, so the app uses it.</div>`)}
    </div>

    <div class="lane-title" style="margin-top:36px">The course project behind it</div>
    <div class="flow">
      ${node("data", "Data", "SQuAD · TREC · SciQ", "Loaded with the Hugging Face and Wikipedia APIs.")}
      ${node("data", "Prepare", "Explore and clean", "Counter, pandas, regex, tokens and lemmas.")}
      ${node("classic", "Classical NLP", "n-grams to embeddings", "BoW/TF-IDF, Naive Bayes, logistic regression, NER, LDA.")}
      ${node("classic", "Neural models", "RNN · LSTM · GRU", "BiLSTM tagger and seq2seq with attention, from scratch.")}
      ${node("llm", "Transformers", "DistilBERT · FLAN-T5", "Fine-tuning, GPT-2, and MiniLM search (RAG).")}
    </div>`;
}

/* ------------------------------------------------------------------ start */
api("/api/health").then((h) => {
  S.health = h;
  if (!h.ai) toast("The AI model is not connected, so summaries and quizzes won't work yet.", true);
  if (S.route === "how") route();
}).catch(() => {});
route();
