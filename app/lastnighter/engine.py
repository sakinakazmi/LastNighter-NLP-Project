"""LastNighter: turns a student's notes into a summary, flashcards, a checked quiz and answers.

Classic NLP (spaCy, regex, IDF, edit distance), our fine-tuned DistilBERT question-type classifier and
MiniLM sentence embeddings run inside the app. A large language model (via Groq) writes the summary,
explanations and quiz questions, and every quiz question it writes is checked before a student sees it.
"""
import math
import random
import re
import time

import numpy as np
from nltk.tokenize import sent_tokenize

from . import llm
from .nlp import (build_concept_matcher, build_spellchecker, chunk_notes, fill_in_blanks, find_abbreviations,
                  find_definitions, in_notes, key_terms, normalize, notes_sentences)
from .onnx_models import Embedder, QuestionTypeClassifier

embedder = Embedder()                    # MiniLM, int8 ONNX
question_type = QuestionTypeClassifier()  # our fine-tuned DistilBERT, int8 ONNX

MAX_LLM_WORDS = 2200        # how much of the notes one AI call reads (keeps each call fast and inside free limits)


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).replace("**", "").strip()


class Notes:
    def __init__(self, text):
        t0 = time.time()
        self.text = text.strip()
        self.sentences = notes_sentences(self.text)
        self.chunks = chunk_notes(self.text) or [(None, " ".join(self.sentences))]
        self.terms = key_terms(self.text, top_n=25)
        self.matcher = build_concept_matcher([t for t, _ in self.terms])
        self.spell = build_spellchecker(self.text)
        self.sent_emb = embedder.encode(self.sentences, normalize_embeddings=True, show_progress_bar=False)
        self.load_seconds = time.time() - t0

    # ---------------------------------------------------------------- helpers
    def overview(self):
        headings = [h for h, _ in self.chunks if h]
        return {"words": len(self.text.split()), "sentences": len(self.sentences), "parts": len(self.chunks),
                "sections": len(dict.fromkeys(headings)), "terms": [t for t, _ in self.terms[:12]]}

    def llm_notes(self, max_words=MAX_LLM_WORDS):
        """The notes as the AI sees them: all of them if short, otherwise parts spread evenly across them."""
        chunks = self.chunks
        if sum(len(c.split()) for _, c in chunks) > max_words:
            k = max(1, max_words // 180)
            idx = sorted({round(i * (len(chunks) - 1) / max(k - 1, 1)) for i in range(k)})
            chunks = [chunks[i] for i in idx]
        out, last = [], None
        for h, c in chunks:
            if h and h != last:
                out.append(f"\n## {h}")
                last = h
            out.append(c)
        return "\n".join(out).strip()

    def best_sentence(self, query, candidates=None):
        sents = candidates or self.sentences
        emb = embedder.encode([query] + sents, normalize_embeddings=True, show_progress_bar=False)
        return sents[int(np.argmax(emb[1:] @ emb[0]))]

    # ---------------------------------------------------------------- summary
    def summary(self):
        data = llm.chat_json(
            "Make a revision summary of the study notes below for the night before an exam.\n"
            "Rules: group it into 2 to 6 sections that follow the notes' own topics. Each section has a short title and "
            "3 to 5 bullet points. Keep the key terms, names and numbers. Use only facts from the notes. "
            "Then give the 3 most important things to remember.\n"
            'Return JSON: {"sections": [{"title": "...", "bullets": ["...", "..."]}], "remember": ["...", "...", "..."]}'
            f"\n\nNotes:\n{self.llm_notes()}", max_tokens=1400)
        sections = []
        for s in data.get("sections", []) if isinstance(data, dict) else []:
            bullets = [_clean(b) for b in s.get("bullets", []) if len(_clean(b).split()) >= 3]
            if bullets:
                sections.append({"title": _clean(s.get("title")) or "Summary", "bullets": bullets})
        remember = [_clean(r) for r in data.get("remember", [])][:3] if isinstance(data, dict) else []
        return {"sections": sections, "remember": remember}

    # ---------------------------------------------------------------- flashcards
    def flashcards(self, n_terms=12):
        cards = [{"front": f"What does {s} stand for?", "back": long, "how": "Abbreviation (regex)"}
                 for s, long in find_abbreviations(self.text).items()]
        cards += [{"front": f"What is {t}?", "back": m, "how": "Definition sentence (regex)"}
                  for t, m in find_definitions(self.sentences)]
        covered = " ".join(c["front"].lower() for c in cards)
        terms = [t for t, _ in self.terms if t.lower() not in covered][:n_terms]
        if terms:
            context = {t: " ".join([s for s in self.sentences if t.lower() in s.lower()][:3]) for t in terms}
            data = llm.chat_json(
                "Make one flashcard for each key term below, using only the notes given for that term. The front is a short, "
                "natural exam question about the term (for example \"What does the left ventricle do?\" or \"What are "
                "platelets?\"), with correct grammar. The back is one short sentence (at most 25 words) a student could "
                "memorize. If the notes do not explain the term, skip it.\n"
                'Return JSON: {"cards": [{"term": "...", "front": "...?", "back": "..."}]}\n\n'
                + "\n".join(f"Term: {t}\nNotes: {c or self.sentences[0]}\n" for t, c in context.items()),
                max_tokens=1400)
            for c in data.get("cards", []) if isinstance(data, dict) else []:
                term, front, back = _clean(c.get("term")), _clean(c.get("front")), _clean(c.get("back"))
                if not front.endswith("?"):
                    front = f"What is {term}?" if term else ""
                if front and back and "not mention" not in back.lower() and "notes do not" not in back.lower():
                    cards.append({"front": front, "back": back, "how": "Key term (spaCy + IDF), explained by AI"})
        return cards

    # ---------------------------------------------------------------- quiz
    def quiz(self, n=8, n_blanks=2):
        want = n + 5                                     # ask for extra questions, then keep only the ones that pass
        data = llm.chat_json(
            f"Write {want} multiple-choice exam questions that test understanding of the study notes below.\n"
            "Rules:\n- Spread the questions across all parts of the notes; each tests a different important fact and has "
            "exactly one correct option.\n- Ask about functions, causes, locations, names, numbers or differences. Do not ask "
            "for a word that only renames the thing in the question.\n- The answer is a short phrase (1 to 6 words) copied "
            "from the notes.\n- Give 3 wrong options of the same kind as the answer (other parts, processes, people or numbers "
            "from the same topic). They must be clearly wrong according to the notes.\n- Do not use \"which of the "
            "following\", \"all of the above\" or \"none of the above\". Do not put the answer in the question.\n"
            'Return JSON: {"questions": [{"question": "...?", "answer": "...", "wrong": ["...", "...", "..."]}]}'
            f"\n\nNotes:\n{self.llm_notes()}", max_tokens=150 * want + 200, temperature=0.4)
        notes_text = self.text
        cands = []
        for d in data.get("questions", []) if isinstance(data, dict) else []:
            if not isinstance(d, dict):
                continue
            q, a = _clean(d.get("question")), _clean(d.get("answer"))
            wrong, seen = [], {a.lower()}
            for w in d.get("wrong", []) if isinstance(d.get("wrong"), list) else []:
                w = _clean(w)
                if w and w.lower() not in seen and a.lower() not in w.lower() and w.lower() not in a.lower():
                    wrong.append(w)
                    seen.add(w.lower())
            if (q.endswith("?") and 4 <= len(q.split()) <= 32 and a and len(a.split()) <= 8 and len(wrong) >= 3
                    and a.lower() not in q.lower() and in_notes(a, notes_text)
                    and not re.search(r"which of the following|all of the above|none of the above", q, re.I)):
                cands.append({"question": q, "answer": a, "wrong": wrong[:3]})
        stats = {"written": len(data.get("questions", [])) if isinstance(data, dict) else 0, "passed_rules": len(cands)}

        # A wrong option must not appear in the question or in the note sentence that holds the answer:
        # that is where synonyms and "also correct" options come from.
        for x in cands:
            ans_sents = [" ".join(normalize(s, False)) for s in self.sentences if in_notes(x["answer"], s)]
            q_norm = " ".join(normalize(x["question"], False))
            a_words = set(normalize(x["answer"], False))
            x["wrong"] = [w for w in x["wrong"] if (wn := " ".join(normalize(w, False)))
                          and wn not in q_norm and not any(wn in s for s in ans_sents) and set(wn.split()) != a_words]
            x["sources"] = [s for s in self.sentences if in_notes(x["answer"], s)] or self.sentences
        cands = [x for x in cands if len(x["wrong"]) >= 3]
        for x in cands:
            x["options"] = random.Random(x["question"]).sample(x["wrong"][:3] + [x["answer"]], 4)

        # Round-trip check: the model answers its own questions from the notes, marking EVERY option it thinks is
        # correct. A question is kept only if exactly one option is correct and it is the intended answer.
        if cands:
            block = "\n\n".join(f"Q{i + 1}. {x['question']}\n" + "\n".join(f"{l}) {o}" for l, o in zip("ABCD", x["options"]))
                                + "\nNotes: " + " ".join(x["sources"][:3]) for i, x in enumerate(cands))
            check = llm.chat_json(
                "For each question, use only its notes to decide which options are correct answers. Several may be correct. "
                'Return JSON: {"answers": [{"q": 1, "correct": ["B"]}]}\n\n' + block,
                max_tokens=40 * len(cands) + 100, temperature=0.0)
            marked = {}
            for item in check.get("answers", []) if isinstance(check, dict) else []:
                try:
                    marked[int(re.sub(r"\D", "", str(item.get("q"))))] = {str(c).strip().upper()[:1] for c in item.get("correct", [])}
                except ValueError:
                    pass
            cands = [x for i, x in enumerate(cands) if marked.get(i + 1) == {"ABCD"[x["options"].index(x["answer"])]}]
        stats["passed_check"] = len(cands)

        # Drop near-duplicates (MiniLM cosine > 0.75) and repeated answers.
        items = []
        if cands:
            q_emb = embedder.encode([x["question"] for x in cands], normalize_embeddings=True, show_progress_bar=False)
            kept, answers = [], set()
            for i, x in enumerate(cands):
                if x["answer"].lower() in answers or (kept and float(np.max(q_emb[kept] @ q_emb[i])) > 0.75):
                    continue
                kept.append(i)
                answers.add(x["answer"].lower())
                items.append(x)
                if len(items) == n:
                    break
        for item, qtype in zip(items, question_type([i["question"] for i in items])):
            item["type"] = qtype
            item["explanation"] = self.best_sentence(item["question"], item["sources"])   # a real sentence from the notes
            item.pop("sources", None)
        stats["kept"] = len(items)

        # Fill-in-the-blank questions come from spaCy NER + our EntityRuler, no AI needed.
        sents = [s for s in self.sentences if sum(w[:1].isupper() for w in s.split()) / max(len(s.split()), 1) < 0.35]
        for b in fill_in_blanks(sents, self.matcher, n=n_blanks):
            items.append({"question": b["question"], "answer": b["answer"], "type": "Fill in the blank",
                          "options": None, "explanation": b["sentence"]})
        return items, stats

    # ---------------------------------------------------------------- ask your notes (RAG)
    def ask(self, question, k=6):
        fixed = self.spell(question)
        sims = self.sent_emb @ embedder.encode([fixed], normalize_embeddings=True, show_progress_bar=False)[0]
        top = np.argsort(-sims)[:k]
        if sims[top[0]] < 0.3:                  # nothing in the notes is close enough: refuse instead of guessing
            return {"fixed": fixed, "answer": None, "sources": []}
        idx = sorted({j for i in top for j in (i - 1, i, i + 1) if 0 <= j < len(self.sentences)})
        context = " ".join(self.sentences[i] for i in idx)
        answer = llm.chat(
            "Answer the student's question using only the notes below, in 1 to 3 clear sentences. "
            f"If the notes do not contain the answer, reply exactly: NOT_IN_NOTES\n\nNotes:\n{context}\n\nQuestion: {fixed}",
            max_tokens=220)
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S).replace("**", "").strip()
        if "NOT_IN_NOTES" in answer:
            return {"fixed": fixed, "answer": None, "sources": []}
        return {"fixed": fixed, "answer": answer, "sources": [(self.sentences[i], float(sims[i])) for i in top[:3]]}
