"""LastNighter web app (Gradio). Run locally with:  python app.py"""
import csv
import json
import os
import tempfile
import time
from html import escape
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
except ImportError:
    pass

import gradio as gr

from lastnighter import llm
from lastnighter.engine import Notes
from lastnighter.nlp import load_notes, markdown_headings
from lastnighter.nlp import grade_answer

HERE = Path(__file__).resolve().parent
EXAMPLES = {"🫀 The human heart": HERE / "examples/the-human-heart.md",
            "🌿 Photosynthesis": HERE / "examples/photosynthesis.md"}
GITHUB = "https://github.com/sakinakazmi/LastNighter-NLP-Project"
MAX_WORDS = 12000
try:
    QTYPE_ACC = json.loads((HERE / "assets/onnx/qtype/info.json").read_text())["trec_test_accuracy"]
except Exception:
    QTYPE_ACC = 0.974

CSS = """
.gradio-container {max-width: 1080px !important; margin: auto;}
.ln-head {background: linear-gradient(135deg, #1e1b4b 0%, #4338ca 55%, #7c3aed 100%); border-radius: 20px; padding: 30px 34px; margin-bottom: 4px;}
.ln-head h1 {color: #fff !important; margin: 0 !important; font-size: 34px !important; letter-spacing: -0.6px;}
.ln-head p {color: #e0e7ff !important; margin: 8px 0 0 0 !important; font-size: 16px; max-width: 720px;}
.ln-badges {margin-top: 14px;} .ln-badges span {display: inline-block; background: rgba(255,255,255,.14); color: #eef2ff; border: 1px solid rgba(255,255,255,.22);
  border-radius: 999px; padding: 4px 11px; margin: 0 6px 6px 0; font-size: 12.5px;}
.ln-card {border: 1px solid #e5e7eb; border-radius: 14px; padding: 16px 18px; margin: 10px 0; background: #ffffff; color: #111827; box-shadow: 0 1px 3px rgba(17,24,39,.06);}
.ln-card h3 {margin: 0 0 8px 0; color: #312e81; font-size: 16px;}
.ln-card ul {margin: 4px 0 0 18px; padding: 0;} .ln-card li {margin: 5px 0; line-height: 1.5;}
.ln-stats {display: flex; gap: 12px; flex-wrap: wrap; margin: 6px 0 10px 0;}
.ln-stat {flex: 1; min-width: 110px; background: #eef2ff; border-radius: 12px; padding: 12px 14px; color: #312e81;}
.ln-stat b {display: block; font-size: 24px;}
.ln-chip {display: inline-block; background: #ede9fe; color: #5b21b6; border-radius: 999px; padding: 3px 10px; margin: 3px 4px 3px 0; font-size: 13px;}
.ln-grid {display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; margin-top: 8px;}
.ln-flash {border: 1px solid #c7d2fe; border-radius: 14px; background: #f8fafc; color: #111827; padding: 14px 16px;}
.ln-flash summary {cursor: pointer; font-weight: 600; color: #312e81; list-style: none;}
.ln-flash summary::after {content: "  (tap to flip)"; color: #6b7280; font-weight: 400; font-size: 12px;}
.ln-flash[open] summary::after {content: "";}
.ln-flash p {margin: 10px 0 4px 0; line-height: 1.5;} .ln-how {color: #6b7280; font-size: 12px;}
.ln-q {font-size: 19px; font-weight: 600; color: #111827; margin-top: 8px; line-height: 1.4;}
.ln-meta {color: #4338ca; font-weight: 700; font-size: 12.5px; text-transform: uppercase; letter-spacing: .5px;}
.ln-good {border-color: #10b981; background: #ecfdf5;} .ln-bad {border-color: #ef4444; background: #fef2f2;} .ln-mid {border-color: #f59e0b; background: #fffbeb;}
.ln-answer {font-size: 18px; line-height: 1.55; color: #111827;}
.ln-src {border-left: 3px solid #a78bfa; background: #faf5ff; color: #374151; padding: 8px 12px; margin: 8px 0; border-radius: 6px; font-size: 14px;}
.ln-score {font-weight: 700; color: #312e81;}
.ln-empty {color: #6b7280; font-style: italic;}
.ln-card b, .ln-card code, .ln-card p, .ln-card li {color: inherit;}
.ln-time {color: #6b7280; font-size: 12.5px; margin-top: 4px;}
.ln-remember {background: #fefce8; border-color: #facc15;}
.ln-foot {text-align: center; color: #6b7280; font-size: 13px; margin-top: 18px;}
.ln-foot a {color: #4338ca;}
.ln-how-row {display: grid; grid-template-columns: 170px 1fr; gap: 6px 14px; margin: 6px 0;}
.ln-how-row b {color: #312e81;}
"""

EMPTY = "<div class='ln-card ln-empty'>Load your notes first: upload a file, paste text or pick an example in tab 1.</div>"
card = lambda body, cls="": f"<div class='ln-card {cls}'>{body}</div>"
took = lambda t0: f"<div class='ln-time'>Done in {time.time() - t0:.1f} s</div>"


def error_card(e):
    msg = str(e) if isinstance(e, llm.LLMError) else "Something went wrong. Please try again."
    if not isinstance(e, llm.LLMError):
        print("ERROR:", repr(e))
    return card(f"<b>Sorry.</b> {escape(msg)}", "ln-mid")


# ---------------------------------------------------------------- tab 1: notes
def ui_load(file, pasted):
    text = ""
    if file is not None:
        try:
            text = load_notes(file if isinstance(file, str) else file.name)
        except Exception:
            return None, card("I couldn't read that file. Try a .pdf, .docx, .txt or .md file, or paste the text.", "ln-mid")
    if pasted and pasted.strip():
        text = (text + "\n" + markdown_headings(pasted)).strip()
    words = text.split()
    if len(words) < 60:
        return None, card("Please upload a file or paste at least a paragraph of notes (60+ words).", "ln-mid")
    note = ""
    if len(words) > MAX_WORDS:
        text = " ".join(words[:MAX_WORDS])
        note = f"<p class='ln-empty'>Your notes are long, so the demo uses the first {MAX_WORDS:,} words.</p>"
    notes = Notes(text)
    ov = notes.overview()
    stats = "".join(f"<div class='ln-stat'><b>{v:,}</b>{k}</div>" for k, v in
                    [("words", ov["words"]), ("sentences", ov["sentences"]), ("sections", ov["sections"] or 1),
                     ("key terms", len(notes.terms))])
    chips = "".join(f"<span class='ln-chip'>{escape(t)}</span>" for t in ov["terms"])
    return notes, card(f"<h3>✅ Notes loaded</h3><div class='ln-stats'>{stats}</div><b>Top terms</b> "
                       f"<span class='ln-how'>(spaCy noun phrases, ranked by how rare they are in general text)</span><br>{chips}"
                       f"{note}<p>Now open <b>Summary</b>, <b>Flashcards</b>, <b>Quiz</b> or <b>Ask your notes</b>.</p>"
                       f"<div class='ln-time'>Analysed in {notes.load_seconds:.1f} s</div>", "ln-good")


def ui_example(name):
    return EXAMPLES[name].read_text()


# ---------------------------------------------------------------- tab 2: summary
def ui_summary(notes):
    if notes is None:
        return EMPTY
    t0 = time.time()
    try:
        s = notes.summary()
    except Exception as e:
        return error_card(e)
    if not s["sections"]:
        return card("I couldn't summarize these notes. Please try again.", "ln-mid")
    out = ""
    if s["remember"]:
        out += card("<h3>⭐ If you remember only three things</h3><ul>" + "".join(f"<li>{escape(r)}</li>" for r in s["remember"])
                    + "</ul>", "ln-remember")
    out += "".join(card(f"<h3>{escape(sec['title'])}</h3><ul>" + "".join(f"<li>{escape(b)}</li>" for b in sec["bullets"])
                        + "</ul>") for sec in s["sections"])
    return out + took(t0)


# ---------------------------------------------------------------- tab 3: flashcards
def ui_cards(notes):
    hidden = gr.DownloadButton(visible=False)
    if notes is None:
        return EMPTY, hidden
    t0 = time.time()
    try:
        cards = notes.flashcards()
    except Exception as e:
        return error_card(e), hidden
    if not cards:
        return card("No flashcards found in these notes.", "ln-mid"), hidden
    grid = "".join(f"<details class='ln-flash'><summary>{escape(c['front'])}</summary><p>{escape(c['back'])}</p>"
                   f"<div class='ln-how'>{escape(c['how'])}</div></details>" for c in cards)
    path = Path(tempfile.mkdtemp()) / "lastnighter-flashcards.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Front", "Back"])
        w.writerows([c["front"], c["back"]] for c in cards)
    return (card(f"<h3>{len(cards)} flashcards</h3>Tap a card to flip it. Download them to import into Anki or Quizlet.")
            + f"<div class='ln-grid'>{grid}</div>" + took(t0),
            gr.DownloadButton(value=str(path), visible=True))


# ---------------------------------------------------------------- tab 4: quiz
def score_line(st):
    return f"<div class='ln-score'>Score: {st['score']} / {len(st['done'])} answered · {len(st['items'])} questions</div>"


def show_question(st):
    it, i, total = st["items"][st["i"]], st["i"], len(st["items"])
    head = card(f"<div class='ln-meta'>Question {i + 1} of {total} · {escape(it['type'])}</div>"
                f"<div class='ln-q'>{escape(it['question'])}</div>")
    mc = bool(it.get("options"))
    return (head, gr.Radio(choices=it["options"] if mc else [], value=None, visible=mc),
            gr.Textbox(value="", visible=not mc), "", score_line(st))


def all_answers(items):
    rows = []
    for i, q in enumerate(items, 1):
        opts = "".join(f"<li>{'<b>' + escape(o) + ' ✓</b>' if o == q['answer'] else escape(o)}</li>" for o in q.get("options") or [])
        rows.append(card(f"<div class='ln-meta'>{i} · {escape(q['type'])}</div><div><b>{escape(q['question'])}</b></div>"
                         + (f"<ul>{opts}</ul>" if opts else f"<p>Answer: <b>{escape(q['answer'])}</b></p>")
                         + (f"<div class='ln-src'>{escape(q['explanation'])}</div>" if q.get("explanation") else "")))
    return "".join(rows)


def ui_quiz(notes, n):
    nothing = lambda msg: (None, msg, gr.Radio(choices=[], visible=False), gr.Textbox(visible=False), "", "", "", "")
    if notes is None:
        return nothing(EMPTY)
    t0 = time.time()
    try:
        items, stats = notes.quiz(int(n))
    except Exception as e:
        return nothing(error_card(e))
    if not items:
        return nothing(card("I couldn't write good questions from these notes. Try longer notes or try again.", "ln-mid"))
    st = {"items": items, "i": 0, "score": 0, "done": []}
    head, radio, box, fb, score = show_question(st)
    checked = (f"<div class='ln-time'>The AI wrote {stats['written']} questions; {stats['passed_rules']} passed the rules, "
               f"{stats['passed_check']} passed the answer check, {stats['kept']} kept after removing near-duplicates. "
               f"Plus fill-in-the-blanks from spaCy. Done in {time.time() - t0:.1f} s</div>")
    return st, head, radio, box, fb, score, all_answers(items), checked


def ui_check(st, choice, typed):
    if not st:
        return st, card("Make a quiz first.", "ln-mid"), ""
    it = st["items"][st["i"]]
    given = (choice if it.get("options") else typed) or ""
    if not given.strip():
        return st, card("Pick or type an answer first.", "ln-mid"), score_line(st)
    verdict = ("correct" if given == it["answer"] else "wrong") if it.get("options") else grade_answer(given, it["answer"])
    if st["i"] not in st["done"]:
        st["done"].append(st["i"])
        st["score"] += verdict == "correct"
    msg = {"correct": ("Correct!", "ln-good"), "almost": ("Almost: check the spelling.", "ln-mid"),
           "wrong": ("Not quite.", "ln-bad")}[verdict]
    why = f"<div class='ln-src'>From your notes: {escape(it['explanation'])}</div>" if it.get("explanation") else ""
    return st, card(f"<b>{msg[0]}</b> The answer is <b>{escape(it['answer'])}</b>.{why}", msg[1]), score_line(st)


def ui_next(st):
    if not st:
        return st, EMPTY, gr.Radio(), gr.Textbox(), "", ""
    st["i"] = (st["i"] + 1) % len(st["items"])
    return (st, *show_question(st))


# ---------------------------------------------------------------- tab 5: ask
def ui_ask(notes, question):
    if notes is None:
        return EMPTY
    if not question or not question.strip():
        return card("Type a question.", "ln-mid")
    t0 = time.time()
    try:
        r = notes.ask(question)
    except Exception as e:
        return error_card(e)
    if r["answer"] is None:
        return card("I couldn't find anything about that in your notes, so I won't guess.", "ln-mid")
    note = (f"<p class='ln-empty'>I read your question as: \"{escape(r['fixed'])}\" (spelling fixed)</p>"
            if r["fixed"].lower() != question.strip().lower() else "")
    src = "".join(f"<div class='ln-src'>{escape(s)} <i>(match {sc:.2f})</i></div>" for s, sc in r["sources"][:2])
    return card(f"<div class='ln-answer'>{escape(r['answer'])}</div>{note}") + card(f"<h3>From your notes</h3>{src}") + took(t0)


# ---------------------------------------------------------------- layout
HOW = f"""
<div class='ln-card'><h3>What runs where</h3>
<div class='ln-how-row'><b>Reading files</b><span>pypdf and python-docx, with regex clean-up for broken PDF lines and headings</span></div>
<div class='ln-how-row'><b>Key terms</b><span>spaCy noun phrases and named entities, ranked by IDF from 18,000+ Wikipedia paragraphs</span></div>
<div class='ln-how-row'><b>Flashcards</b><span>regex finds abbreviations and definition sentences; the AI explains the remaining key terms</span></div>
<div class='ln-how-row'><b>Question type</b><span>DistilBERT we fine-tuned on TREC; the copy in this app scores {QTYPE_ACC * 100:.1f}% on the test set</span></div>
<div class='ln-how-row'><b>Quiz checking</b><span>every AI question must pass rules, a round-trip answer check and MiniLM near-duplicate removal</span></div>
<div class='ln-how-row'><b>Fill-in-the-blank</b><span>spaCy NER plus a custom EntityRuler built from your key terms</span></div>
<div class='ln-how-row'><b>Ask your notes</b><span>spelling fixed with minimum edit distance, MiniLM retrieval (RAG), and the AI refuses when the notes don't cover it</span></div>
<div class='ln-how-row'><b>AI model</b><span>an open-source LLM (GPT-OSS) on Groq for writing; everything else runs inside this app on a CPU</span></div>
</div>
<div class='ln-card'><h3>Results from our experiments</h3><ul>
<li>Question-type classifier: fine-tuned DistilBERT beat GRU, LSTM, RNN and TF-IDF baselines (97.4% vs 89.2% for the best RNN).</li>
<li>Answering from notes: retrieval raised F1 on SQuAD from 4.8 (model alone) to 64.3 (with RAG).</li>
<li>Finding the right paragraph: MiniLM puts it in the top 3 for 84% of questions.</li></ul>
<p>The full training notebook and report are on <a href='{GITHUB}' target='_blank'>GitHub</a>.</p></div>
"""

theme = gr.themes.Soft(primary_hue="indigo", secondary_hue="violet", neutral_hue="slate",
                       font=[gr.themes.GoogleFont("Inter"), "system-ui", "sans-serif"])
GR6 = int(gr.__version__.split(".")[0]) >= 6          # Gradio 6 moved theme and css from Blocks() to launch()
# Always use the light look (the cards are designed for it), without reloading the page.
LIGHT = """<script>(function () {
  const light = () => [document.documentElement, document.body].forEach(el => {
    if (el && el.classList.contains("dark")) el.classList.remove("dark");   // only when needed, or it loops
  });
  new MutationObserver(light).observe(document.documentElement, {attributes: true, subtree: true, attributeFilter: ["class"]});
  light();
})();</script>"""
style = dict(theme=theme, css=CSS, head=LIGHT)

with gr.Blocks(title="LastNighter: AI study buddy", **({} if GR6 else style)) as demo:
    gr.HTML("<div class='ln-head'><h1>LastNighter</h1><p>Your study buddy for the night before the exam. Upload your notes "
            "and get a revision summary, flashcards, a checked practice quiz and answers to your questions, all from your "
            "own notes.</p><div class='ln-badges'><span>spaCy NER</span><span>Fine-tuned DistilBERT</span>"
            "<span>MiniLM RAG</span><span>Open-source LLM via Groq</span><span>PDF · Word · text</span></div></div>")
    if not llm.available():
        gr.HTML(card("<b>Setup needed:</b> add a <code>GROQ_API_KEY</code> secret so the AI features can run.", "ln-mid"))
    notes_state, quiz_state = gr.State(None, time_to_live=1800), gr.State(None, time_to_live=1800)   # free memory after 30 min

    with gr.Tab("1 · Your notes"):
        gr.Markdown("**Try an example**, or use your own notes below.")
        with gr.Row():
            ex_btns = [gr.Button(name, size="sm") for name in EXAMPLES]
        with gr.Row():
            file_in = gr.File(label="Upload notes (.pdf, .docx, .txt or .md)", file_types=[".pdf", ".docx", ".txt", ".md"], scale=1)
            text_in = gr.Textbox(lines=10, max_lines=18, label="...or paste your notes here", scale=1)
        load_btn = gr.Button("Load notes", variant="primary", size="lg")
        status = gr.HTML()
    with gr.Tab("2 · Summary"):
        sum_btn = gr.Button("Summarize my notes", variant="primary")
        sum_out = gr.HTML()
    with gr.Tab("3 · Flashcards"):
        with gr.Row():
            card_btn = gr.Button("Make flashcards", variant="primary", scale=3)
            card_dl = gr.DownloadButton("⬇ Download (CSV)", visible=False, scale=1)
        card_out = gr.HTML()
    with gr.Tab("4 · Quiz"):
        with gr.Row(equal_height=True):
            n_q = gr.Slider(4, 12, value=8, step=1, label="Number of questions", scale=3)
            quiz_btn = gr.Button("Make a quiz", variant="primary", scale=1)
        score_out = gr.HTML()
        q_head = gr.HTML()
        q_choice = gr.Radio(choices=[], label="Your answer", visible=False)
        q_text = gr.Textbox(label="Type the missing word(s)", visible=False)
        with gr.Row():
            check_btn = gr.Button("Check answer", variant="primary")
            next_btn = gr.Button("Next question →")
        feedback = gr.HTML()
        quiz_info = gr.HTML()
        with gr.Accordion("Show all questions and answers", open=False):
            all_out = gr.HTML()
    with gr.Tab("5 · Ask your notes"):
        with gr.Row(equal_height=True):
            ask_in = gr.Textbox(label="Your question", placeholder="e.g. What does the left ventricle do?", scale=4)
            ask_btn = gr.Button("Ask", variant="primary", scale=1)
        ask_out = gr.HTML()
    with gr.Tab("How it works"):
        gr.HTML(HOW)
        gr.Image(str(HERE / "static/pipeline.png"), label="Pipeline", show_label=True, interactive=False)
        gr.Image(str(HERE / "static/results.png"), label="Experiment results", show_label=True, interactive=False)
    gr.HTML(f"<div class='ln-foot'>Built by Sakina Abbas, Ayesha Mansoor and Naqiya Ali · NLP project, COMSATS University "
            f"Islamabad · <a href='{GITHUB}' target='_blank'>Code on GitHub</a></div>")

    for b in ex_btns:
        b.click(ui_example, gr.State(b.value), text_in).then(lambda: None, None, file_in).then(
            ui_load, [file_in, text_in], [notes_state, status])
    load_btn.click(ui_load, [file_in, text_in], [notes_state, status], api_name="load")
    sum_btn.click(ui_summary, notes_state, sum_out, api_name="summary")
    card_btn.click(ui_cards, notes_state, [card_out, card_dl], api_name="cards")
    quiz_btn.click(ui_quiz, [notes_state, n_q], [quiz_state, q_head, q_choice, q_text, feedback, score_out, all_out, quiz_info],
                   api_name="quiz")
    check_btn.click(ui_check, [quiz_state, q_choice, q_text], [quiz_state, feedback, score_out])
    next_btn.click(ui_next, quiz_state, [quiz_state, q_head, q_choice, q_text, feedback, score_out])
    ask_btn.click(ui_ask, [notes_state, ask_in], ask_out, api_name="ask")
    ask_in.submit(ui_ask, [notes_state, ask_in], ask_out)

demo.queue(default_concurrency_limit=2, max_size=20)   # small free server: 2 jobs at a time

if __name__ == "__main__":
    port = os.environ.get("PORT")              # Cloud Run tells the app which port to listen on
    demo.launch(**({"server_name": "0.0.0.0", "server_port": int(port)} if port else {}), **(style if GR6 else {}))
