# LastNighter: a study buddy for the night before the exam

Upload your notes (PDF, Word, text or Markdown) and LastNighter gives you:

- **A revision summary**, grouped by topic, with the three things to remember
- **Flashcards** you can flip, or download as CSV for Anki or Quizlet
- **A practice quiz**, with multiple-choice and fill-in-the-blank questions, answer checking and a score
- **Ask your notes**: a chatbot, open from any page, that answers from your notes, cites the sentences it used, remembers the conversation and can quiz you
- **Tonight's plan**: four steps with time estimates that tick off as you study, plus your quiz accuracy by topic and question type
- **How it works**: what happened to your notes at each step, and how each model scored in our experiments

## How it works

| Part | Method |
|---|---|
| Reading files | pypdf and python-docx, plus regex clean-up |
| Key terms | spaCy noun phrases and entities, ranked by IDF from 18,000+ Wikipedia paragraphs |
| Flashcards | Regex for abbreviations and definition sentences, plus AI explanations of key terms |
| Question type | DistilBERT fine-tuned on TREC (6 question types) |
| Quiz quality | Rule filters, a round-trip answer check, and MiniLM near-duplicate removal |
| Fill-in-the-blank | spaCy NER plus a custom EntityRuler built from the notes' key terms |
| Ask your notes | Edit-distance spell checker, MiniLM retrieval (RAG) with numbered citations, conversation memory, and a clear label when the notes don't cover the question |
| Tonight's plan | Topic sizes from the notes' headings, key terms (noun phrases × IDF), and sentences with numbers found by spaCy NER |
| Writing | An open-source LLM (GPT-OSS) on Groq's free API |
| Running small | MiniLM and DistilBERT exported to int8 ONNX, so the app needs no PyTorch and fits a 512 MB server |
| Web app | A FastAPI server (`app.py`) and a hand-made page in `web/` (HTML, CSS and JavaScript, no framework) |

Built by Sakina Abbas, Ayesha Mansoor and Naqiya Ali as the NLP (AIC365) final project at COMSATS University
Islamabad. The training notebook, experiments and report are on
[GitHub](https://github.com/sakinakazmi/LastNighter-NLP-Project).

## Run it yourself

```bash
pip install -r requirements.txt
# (the build scripts also need: pip install torch transformers datasets scikit-learn onnx)
cp .env.example .env        # then paste your Groq key into .env
python build/build_assets.py   # optional: rebuild word statistics and retrain the question-type model
python build/export_onnx.py    # optional: re-export both models to int8 ONNX
python app.py                  # then open http://127.0.0.1:7860
```
