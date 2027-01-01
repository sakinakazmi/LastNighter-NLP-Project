"""The classic NLP parts of LastNighter, taken from the course notebook.

Reading files, sentence splitting, key terms (spaCy noun chunks x IDF), abbreviation and
definition flashcards (regex), a spell checker (minimum edit distance), answer grading and
fill-in-the-blank questions (spaCy NER + a custom EntityRuler).
"""
import json
import math
import os
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import docx
import nltk
import numpy as np
import spacy
from pypdf import PdfReader

ASSETS = Path(__file__).resolve().parent.parent / "assets"

for _pkg in ("punkt", "punkt_tab", "stopwords"):
    try:
        nltk.data.find(f"tokenizers/{_pkg}" if _pkg.startswith("punkt") else f"corpora/{_pkg}")
    except LookupError:
        nltk.download(_pkg, quiet=True)
from nltk.corpus import stopwords  # noqa: E402
from nltk.tokenize import sent_tokenize  # noqa: E402

STOP = set(stopwords.words("english"))
nlp = spacy.load("en_core_web_sm")

_stats = json.loads((ASSETS / "word_stats.json").read_text())
IDF = _stats["idf"]
MAX_IDF = max(IDF.values())
BACKGROUND_FREQ = Counter(_stats["freq"])


# ---------------------------------------------------------------- reading notes
def split_heading(block):
    """'== Calvin cycle ==\\nText...' -> ('Calvin cycle', 'Text...')"""
    m = re.match(r"^=+\s*(.+?)\s*=+\s*\n?", block)
    return (m.group(1), block[m.end():].strip()) if m else (None, block.strip())


def read_docx(path):
    lines = []
    for p in docx.Document(path).paragraphs:
        if not p.text.strip():
            continue
        lines.append(f"== {p.text.strip()} ==" if p.style.name.startswith(("Heading", "Title")) else p.text.strip())
    return "\n".join(lines)


def read_pdf(path):
    pages = [p.extract_text() or "" for p in PdfReader(path).pages]
    text = "\n".join(pages)
    text = re.sub(r"-\n(\w)", r"\1", text)            # re-join words hyphenated across lines
    text = re.sub(r"(?<![.!?:])\n(?!\n)", " ", text)  # join broken lines inside sentences
    return text


def markdown_headings(text):
    """'# Heading' or '## Heading' lines (from .txt or .md notes) -> '== Heading =='."""
    return re.sub(r"^#{1,6}\s+(.+?)\s*#*\s*$", r"== \1 ==", text, flags=re.M)


def load_notes(path):
    """Read notes from a .pdf, .docx, .md or .txt file."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return read_pdf(path)
    if ext == ".docx":
        return read_docx(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        return markdown_headings(f.read())


# ---------------------------------------------------------------- sentences and chunks
def notes_sentences(text):
    body = re.sub(r"^=+.*=+\s*$", " ", text, flags=re.M)          # drop '== heading ==' lines
    body = re.sub(r"\s+", " ", body)
    return [s.text.strip() for s in nlp(body).sents if len(s.text.split()) >= 5]


def chunk_notes(text, max_words=180):
    """Split notes into chunks of whole sentences, keeping the section heading of each chunk."""
    chunks, heading = [], None
    for block in re.split(r"\n(?==+ )", text):
        h, body = split_heading(block)
        heading = h or heading
        current = []
        for s in sent_tokenize(re.sub(r"\s+", " ", body)):
            if current and len(" ".join(current).split()) + len(s.split()) > max_words:
                chunks.append((heading, " ".join(current)))
                current = []
            current.append(s)
        if current:
            chunks.append((heading, " ".join(current)))
    return [(h, c) for h, c in chunks if len(c.split()) >= 12]


def normalize(text, remove_stop=True):
    text = text.lower()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^a-z0-9\s']", " ", text)
    tokens = [t.strip("'") for t in text.split() if t.strip("'")]
    return [t for t in tokens if t not in STOP] if remove_stop else tokens


# ---------------------------------------------------------------- regex flashcards
ABBREV = re.compile(r"((?:[A-Za-z][\w-]*\s+){1,6}?)\(([A-Z][A-Za-z]*[A-Z]+s?)\)")


def find_abbreviations(text):
    cards = {}
    for m in ABBREV.finditer(text):
        short = m.group(2).rstrip("s")
        words = [w.strip(",;:.") for w in m.group(1).split()]
        if any(len(w) > 1 and w.isupper() for w in words):
            continue
        n = sum(1 for ch in short if ch.isupper())
        for k in range(min(len(words), n + 1), 0, -1):
            if words[-k] and words[-k][0].lower() == short[0].lower():
                cards[short] = " ".join(words[-k:])
                break
    return cards


STOP_SMALL = {"by", "the", "a", "an", "in", "on", "at", "to", "for", "with", "from", "this", "that", "these", "it",
              "they", "which"}
DEFINITION = re.compile(r"^(?:An?\s+|The\s+)?([A-Z][\w\s-]{2,40}?)\s+(?:is|are|refers to|means|is defined as)\s+"
                        r"((?:a|an|the)\s.{15,})$")


def find_definitions(sentences):
    out = []
    for s in sentences:
        m = DEFINITION.match(s.strip())
        term_words = m.group(1).lower().split() if m else []
        if m and len(term_words) <= 4 and all(w not in STOP_SMALL for w in term_words) and not term_words[0].endswith("ed"):
            meaning = m.group(2).strip().rstrip(".")
            out.append((m.group(1).strip(), meaning if len(meaning) <= 220 else meaning[:217].rsplit(" ", 1)[0] + "..."))
    return out


# ---------------------------------------------------------------- key terms
def key_terms(text, top_n=15, pipeline=None):
    """Noun phrases and names that are frequent in YOUR notes but rare in general text."""
    doc = (pipeline or nlp)(text)
    counts, shown = Counter(), {}
    for chunk in doc.noun_chunks:
        toks = [t for t in chunk if t.is_alpha and not t.is_stop and t.pos_ in ("NOUN", "PROPN", "ADJ")]
        if not toks or toks[-1].pos_ not in ("NOUN", "PROPN") or len(toks) > 4:
            continue
        key = " ".join(t.lemma_.lower() for t in toks)
        counts[key] += 1
        shown.setdefault(key, " ".join(t.text for t in toks))
    for ent in doc.ents:
        if ent.label_ in ("PERSON", "ORG", "GPE", "NORP", "EVENT", "PRODUCT", "LAW", "CONCEPT"):
            key = ent.text.lower()
            counts[key] += 1
            shown.setdefault(key, ent.text)
    score = {k: (1 + math.log(c)) * np.mean([IDF.get(w, MAX_IDF) for w in k.split()])
             for k, c in counts.items() if len(k) > 2}
    return [(shown[k], round(float(s), 1)) for k, s in sorted(score.items(), key=lambda x: -x[1])[:top_n]]


def is_specific(term):
    """Multi-word terms, or single words that are rare in general text (not 'energy', 'plants')."""
    return len(term.split()) > 1 or IDF.get(term.lower(), MAX_IDF) >= 6


def build_concept_matcher(terms):
    """A PhraseMatcher that tags the notes' own key terms as CONCEPT entities (like a spaCy EntityRuler,
    but it shares the one spaCy model, so every user's notes don't load another copy)."""
    from spacy.matcher import PhraseMatcher
    matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
    matcher.add("CONCEPT", [nlp.make_doc(t) for t in terms if is_specific(t)])
    return matcher


BLANK_LABELS = {"CONCEPT", "PERSON", "ORG", "GPE", "DATE", "CARDINAL", "PERCENT", "QUANTITY", "NORP", "EVENT"}


def concept_entities(doc, matcher):
    """spaCy's own entities plus our CONCEPT matches; our matches win where they overlap."""
    from spacy.tokens import Span
    from spacy.util import filter_spans
    concepts = [Span(doc, s, e, label="CONCEPT") for _, s, e in matcher(doc)]
    return filter_spans(concepts + list(doc.ents))


def fill_in_blanks(sents, matcher, n=6):
    out, used = [], set()
    for doc in nlp.pipe(sents):
        ents = [e for e in concept_entities(doc, matcher)
                if e.label_ in BLANK_LABELS and e.text.lower() not in used and len(e.text) > 2]
        if not ents or not (8 <= len(doc) <= 45):
            continue
        ent = max(ents, key=lambda e: (e.label_ == "CONCEPT", len(e.text)))
        used.add(ent.text.lower())
        out.append({"question": doc.text[:ent.start_char] + "_____" + doc.text[ent.end_char:],
                    "answer": ent.text, "label": ent.label_, "sentence": doc.text})
        if len(out) == n:
            break
    return out


# ---------------------------------------------------------------- spelling and grading
@lru_cache(maxsize=200_000)
def edit_distance(a, b):
    """Minimum edit distance where swapping two neighbouring letters counts as one edit ('teh' -> 'the')."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


CHAT_WORDS = ("quiz", "quizzes", "flashcard", "flashcards", "summarise", "summarize", "summary", "simpler", "simply",
              "explain", "mnemonic", "recap", "revise", "revision", "exam", "eli5", "hi", "hello", "thanks", "ok", "okay")


def build_spellchecker(extra_text=""):
    freq = BACKGROUND_FREQ.copy()
    for w in CHAT_WORDS:
        freq[w] += 50                     # everyday words students type to a study chatbot are never "typos"
    notes_words = {w for w in re.findall(r"[a-z]+", extra_text.lower()) if len(w) >= 6 and w not in STOP}
    for w in re.findall(r"[a-z]+", extra_text.lower()):
        freq[w] += 5                      # words from the student's own notes count extra
    by_len = {}
    for w, c in freq.items():
        if c >= 3:
            by_len.setdefault(len(w), []).append(w)

    def correct(word, max_dist=2):
        w = word.lower()
        if freq.get(w, 0) >= 3 or not w.isalpha() or len(w) <= 2:
            return word
        cands = []
        for n in range(len(w) - max_dist, len(w) + max_dist + 1):
            for k in by_len.get(n, ()):
                if k[0] == w[0] or k[-1] == w[-1]:          # cheap filter before the edit distance
                    d = edit_distance(w, k)
                    if d <= max_dist:
                        # a word from the student's own notes wins over a general word one edit closer
                        cands.append((d - 1.5 * (k in notes_words), -freq[k], k))
        return min(cands)[2] if cands else word

    def fix(sentence):
        out = " ".join(correct(w) for w in re.findall(r"\w+|[^\w\s]", sentence))
        return re.sub(r"\s+([?.!,;:])", r"\1", out)
    return fix


def grade_answer(student, correct):
    """Exact -> 'correct'; close spelling or partly right -> 'almost'; otherwise 'wrong'."""
    s, c = " ".join(normalize(student, False)), " ".join(normalize(correct, False))
    if not s:
        return "wrong"
    if s == c or (len(c) > 3 and c in s):
        return "correct"
    if edit_distance(s, c) <= max(1, round(0.2 * len(c))):
        return "almost"
    s_words, c_words = set(s.split()), set(c.split())
    return "almost" if len(s_words & c_words) / max(len(c_words), 1) >= 0.5 else "wrong"


def in_notes(answer, notes):
    """True if the answer (or nearly all of its words) appears in the notes."""
    a, n = " ".join(normalize(answer, False)), " ".join(normalize(notes, False))
    if a and a in n:
        return True
    words = [w for w in a.split() if w not in STOP_SMALL]
    n_words = set(n.split())
    return bool(words) and sum(w in n_words for w in words) / len(words) >= 0.8
