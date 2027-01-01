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
                  find_definitions, in_notes, key_terms, nlp, normalize, notes_sentences)
from .onnx_models import Embedder, QuestionTypeClassifier

embedder = Embedder()                    # MiniLM, int8 ONNX
question_type = QuestionTypeClassifier()  # our fine-tuned DistilBERT, int8 ONNX

MAX_LLM_WORDS = 2200        # how much of the notes one AI call reads (keeps each call fast and inside free limits)
NUMBER_LABELS = {"CARDINAL", "QUANTITY", "PERCENT", "DATE", "TIME", "MONEY"}


def _clean(s):
    s = str(s or "").replace("\u2011", "-").replace("\u00a0", " ").replace("**", "")
    return re.sub(r"\s+", " ", s).strip()


class Notes:
    def __init__(self, text):
        t0 = time.time()
        self.text = text.strip()
        self.sentences = notes_sentences(self.text)
        self.chunks = chunk_notes(self.text) or [(None, " ".join(self.sentences))]
        doc = nlp(self.text)                               # one spaCy pass, shared by key terms and entity stats
        self.terms = key_terms(self.text, top_n=25, pipeline=lambda _: doc)
        self.facts = self._number_facts(doc)
        self.noun_phrases = sum(1 for _ in doc.noun_chunks)
        del doc
        self.abbreviations = len(find_abbreviations(self.text))
        self.definitions = len(find_definitions(self.sentences))
        self.matcher = build_concept_matcher([t for t, _ in self.terms])
        self.spell = build_spellchecker(self.text)
        self.sent_emb = embedder.encode(self.sentences, normalize_embeddings=True, show_progress_bar=False)
        self.load_seconds = time.time() - t0

    # ---------------------------------------------------------------- helpers
    def _number_facts(self, doc, top=4):
        """Sentences that hold a number, date or amount (spaCy NER): the facts students most often need to memorize."""
        marks = {_clean(ent.text) for ent in doc.ents if ent.label_ in NUMBER_LABELS and 1 < len(ent.text) < 30
                 and _clean(ent.text).lower() not in ("one", "only one")}
        facts = []
        for s in self.sentences:
            hit = sorted((m for m in marks if re.search(rf"(?<!\w){re.escape(m)}(?!\w)", s)), key=len, reverse=True)
            hit = [m for i, m in enumerate(hit) if not any(m in longer for longer in hit[:i])]
            if hit and 6 <= len(s.split()) <= 34:
                facts.append({"text": s, "marks": hit[:3], "digits": any(ch.isdigit() for m in hit for ch in m)})
        facts.sort(key=lambda f: not f["digits"])              # sentences with real digits first
        return [{"text": f["text"], "marks": f["marks"], "topic": self.topic_of(f["text"])} for f in facts[:top]]

    def topics(self):
        """Each section of the notes with its word count, in the order it appears."""
        words = {}
        for h, c in self.chunks:
            key = h or "Introduction"
            words[key] = words.get(key, 0) + len(c.split())
        return [{"title": k, "words": v} for k, v in words.items()]

    def topic_of(self, sentence):
        """The section heading that holds this sentence."""
        probe = " ".join(str(sentence).split())[:60].lower()
        for h, c in self.chunks:
            if probe and probe in " ".join(c.split()).lower():
                return h or "Introduction"
        return None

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
            "- Add \"why\": one short sentence (at most 22 words) that explains why the answer is right, as a key "
            "learning point a student can memorize.\n"
            'Return JSON: {"questions": [{"question": "...?", "answer": "...", "wrong": ["...", "...", "..."], "why": "..."}]}'
            f"\n\nNotes:\n{self.llm_notes()}", max_tokens=185 * want + 200, temperature=0.4)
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
                cands.append({"question": q, "answer": a, "wrong": wrong[:3], "why": _clean(d.get("why"))[:220]})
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
                          "options": None, "explanation": b["sentence"], "why": ""})
        return items, stats

    # ---------------------------------------------------------------- study chat (multi-turn RAG)
    def chat(self, message, history=(), k=6):
        """A chatbot over the notes: it remembers the conversation, cites the sentences it used and suggests
        follow-up questions. History is a list of {"role": "user"|"assistant", "content": "..."}."""
        fixed = self.spell(message)
        history = [h for h in history if h.get("role") in ("user", "assistant") and h.get("content")][-6:]
        last_user = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
        # Follow-ups like "why?" or "what about the right one?" are searched together with the last question.
        query = fixed if len(fixed.split()) > 6 or not last_user else f"{last_user} {fixed}"
        sims = self.sent_emb @ embedder.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]
        top = [int(i) for i in np.argsort(-sims)[:k]]
        if float(sims[top[0]]) >= 0.3:                       # a clear match: the best sentences and their neighbours
            idx = sorted({j for i in top[:4] for j in (i - 1, i, i + 1) if 0 <= j < len(self.sentences)})
        else:                                                # a broad request ("quiz me", "what matters most?"): a spread of the notes
            step = max(1, len(self.sentences) // 12)
            idx = sorted(set(range(0, len(self.sentences), step)) | set(top[:2]))[:14]
        numbered = "\n".join(f"[{n + 1}] {self.sentences[i]}" for n, i in enumerate(idx))
        convo = "\n".join(f"{'Student' if h['role'] == 'user' else 'You'}: {_clean(h['content'])[:600]}" for h in history)
        data = llm.chat_json(
            "You are LastNighter, a friendly study buddy chatting with a student the night before an exam.\n"
            "Answer the student's latest message using the numbered sentences from their notes. Rules:\n"
            "- Be clear and short: 1 to 4 sentences, or a few short lines starting with '- ' if a list helps.\n"
            "- After each fact, cite the sentence numbers you used, like [2] or [1][3].\n"
            "- If the question is about something the notes do not cover, set in_notes to false, say so in one short "
            "sentence, then give a brief general answer that starts with 'In general,'. Never pretend general knowledge "
            "is from the notes.\n"
            "- If the student asks you to quiz them, ask ONE question from the notes and wait for their answer (do not "
            "give the answer yet). If they then answer, tell them if they were right and why, citing the notes.\n"
            "- Greetings, thanks, 'explain it simpler' or 'what should I remember?' are fine: respond naturally, using the notes.\n"
            "- Then suggest 3 short follow-up questions the student could ask next about these notes.\n"
            'Return JSON: {"answer": "...", "in_notes": true, "follow_ups": ["...", "...", "..."]}\n\n'
            f"Sentences from the notes:\n{numbered}\n\n"
            f"Conversation so far:\n{convo or '(new conversation)'}\n\nStudent: {fixed}",
            max_tokens=700, temperature=0.3)
        data = data if isinstance(data, dict) else {}
        answer = re.sub(r"<think>.*?</think>", "", str(data.get("answer") or ""), flags=re.S)
        answer = "\n".join(_clean(line) for line in answer.splitlines() if _clean(line))
        if not answer:
            raise llm.LLMError("The AI didn't answer. Please try again.")
        order = []                                           # renumber citations 1, 2, 3 in the order they are used
        for n in re.findall(r"\[(\d+)\]", answer):
            if 0 < int(n) <= len(idx) and int(n) not in order:
                order.append(int(n))
        answer = re.sub(r"\[(\d+)\]", lambda m: f"[{order.index(int(m[1])) + 1}]" if int(m[1]) in order else "", answer)
        sources = [{"n": new + 1, "text": self.sentences[idx[old - 1]], "topic": self.topic_of(self.sentences[idx[old - 1]])}
                   for new, old in enumerate(order)]
        follow = data.get("follow_ups") if isinstance(data.get("follow_ups"), list) else []
        return {"fixed": fixed, "answer": answer, "in_notes": bool(data.get("in_notes", True)), "sources": sources,
                "follow_ups": [_clean(f) for f in follow if _clean(f)][:3]}
