"""LastNighter web app: a small FastAPI server plus a hand-made page in web/.

Run locally with:  python app.py   (then open http://127.0.0.1:7860)
"""
import json
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
except ImportError:
    pass

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from lastnighter import llm
from lastnighter.engine import Notes
from lastnighter.nlp import grade_answer, load_notes, markdown_headings

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
EXAMPLES = {"heart": HERE / "examples/the-human-heart.md", "photosynthesis": HERE / "examples/photosynthesis.md"}
MAX_WORDS = 12000
MAX_UPLOAD = 15 * 1024 * 1024
try:
    QTYPE_ACC = json.loads((HERE / "assets/onnx/qtype/info.json").read_text())["trec_test_accuracy"]
except Exception:
    QTYPE_ACC = 0.968

# ---------------------------------------------------------------- sessions
# Each visitor's analysed notes live in memory for 30 minutes. The page keeps the text too, so if the
# server restarts (or wakes from sleep) it simply sends the notes again.
SESSIONS, MAX_SESSIONS, TTL = {}, 12, 30 * 60
LOCK = threading.Lock()
WORK = threading.BoundedSemaphore(2)          # at most 2 heavy jobs at once on a small server


def _sweep():
    now = time.time()
    with LOCK:
        for k in [k for k, (_, t) in SESSIONS.items() if now - t > TTL]:
            SESSIONS.pop(k, None)
        while len(SESSIONS) > MAX_SESSIONS:
            SESSIONS.pop(min(SESSIONS, key=lambda k: SESSIONS[k][1]))


def _notes(sid):
    with LOCK:
        hit = SESSIONS.get(sid or "")
        if hit:
            SESSIONS[sid] = (hit[0], time.time())
    if not hit:
        raise HTTPException(410, "session-expired")
    return hit[0]


def _run(fn, *args):
    """Run one heavy job, turning AI errors into a friendly message."""
    with WORK:
        try:
            return fn(*args)
        except llm.LLMError as e:
            raise HTTPException(503, str(e))
        except HTTPException:
            raise
        except Exception as e:                  # keep the server alive, tell the page something went wrong
            print("ERROR:", repr(e), flush=True)
            raise HTTPException(500, "Something went wrong on our side. Please try again.")


# ---------------------------------------------------------------- app
app = FastAPI(title="LastNighter", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=800)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.mount("/web", StaticFiles(directory=WEB), name="web")


@app.exception_handler(HTTPException)
async def _errors(_, exc):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
def health():
    return {"ok": True, "ai": llm.available(), "qtype_accuracy": QTYPE_ACC}


@app.get("/api/example/{name}")
def example(name: str):
    if name not in EXAMPLES:
        raise HTTPException(404, "No such example.")
    return {"text": EXAMPLES[name].read_text()}


@app.post("/api/load")
def load(file: UploadFile | None = File(None), text: str = Form("")):
    raw = ""
    if file is not None and file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext not in {".pdf", ".docx", ".txt", ".md"}:
            raise HTTPException(400, "Please upload a .pdf, .docx, .txt or .md file.")
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(400, "That file is over 15 MB. Try a smaller file or paste the text.")
        with tempfile.NamedTemporaryFile(suffix=ext, delete=True) as tmp:
            tmp.write(data)
            tmp.flush()
            try:
                raw = load_notes(tmp.name)
            except Exception:
                raise HTTPException(400, "I couldn't read that file. Try another one, or paste the text.")
    if text.strip():
        raw = (raw + "\n" + markdown_headings(text)).strip()
    words = raw.split()
    if len(words) < 60:
        raise HTTPException(400, "Please add at least a paragraph of notes (60+ words).")
    trimmed = len(words) > MAX_WORDS
    if trimmed:
        raw = " ".join(words[:MAX_WORDS])
    notes = _run(Notes, raw)
    _sweep()
    sid = secrets.token_urlsafe(16)
    with LOCK:
        SESSIONS[sid] = (notes, time.time())
    ov = notes.overview()
    return {"session": sid, "words": ov["words"], "sentences": ov["sentences"], "sections": ov["sections"] or 1,
            "chunks": ov["parts"], "noun_phrases": notes.noun_phrases,
            "terms": [{"term": t, "score": sc} for t, sc in notes.terms[:14]], "term_count": len(notes.terms),
            "topics": notes.topics(), "facts": notes.facts,
            "abbreviations": notes.abbreviations, "definitions": notes.definitions,
            "seconds": round(notes.load_seconds, 2), "trimmed": trimmed, "text": raw}


class Req(BaseModel):
    session: str
    n: int = 8
    question: str = ""
    history: list[dict] = []


@app.post("/api/summary")
def summary(r: Req):
    t0 = time.time()
    s = _run(_notes(r.session).summary)
    if not s["sections"]:
        raise HTTPException(500, "I couldn't summarize these notes. Please try again.")
    return {**s, "seconds": round(time.time() - t0, 1)}


@app.post("/api/flashcards")
def flashcards(r: Req):
    t0 = time.time()
    cards = _run(_notes(r.session).flashcards)
    return {"cards": cards, "seconds": round(time.time() - t0, 1)}


@app.post("/api/quiz")
def quiz(r: Req):
    t0 = time.time()
    n = max(4, min(int(r.n), 12))               # the total the student asked for: n - 2 multiple choice + 2 fill-in-the-blanks
    items, stats = _run(_notes(r.session).quiz, n - 2)
    if not items:
        raise HTTPException(500, "I couldn't write good questions from these notes. Try again, or use longer notes.")
    notes = _notes(r.session)
    for it in items:
        it["topic"] = notes.topic_of(it.get("explanation") or "")
    return {"items": items, "stats": stats, "seconds": round(time.time() - t0, 1)}


@app.post("/api/chat")
def chat(r: Req):
    q = r.question.strip()[:500]
    if not q:
        raise HTTPException(400, "Type a message first.")
    t0 = time.time()
    res = _run(_notes(r.session).chat, q, r.history[-8:])
    return {**res, "changed": res["fixed"].lower() != q.lower(), "seconds": round(time.time() - t0, 1)}


class Grade(BaseModel):
    given: str
    answer: str


@app.post("/api/grade")
def grade(g: Grade):
    return {"verdict": grade_answer(g.given[:200], g.answer[:200])}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 7860))
    host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    uvicorn.run(app, host=host, port=port, log_level="warning", timeout_keep_alive=30)
