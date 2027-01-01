# LastNighter: a study buddy for the night before the exam

Lab Final Project for **AIC365 Natural Language Processing**, COMSATS University Islamabad (December 2026).

**Group:** Sakina Abbas (FA23-BDS-055), Ayesha Mansoor (FA23-BDS-006), Naqiya Ali (FA23-BDS-064)

LastNighter reads your study notes and turns them into a summary, flashcards, a quiz and an "Ask your notes" chat, using classic NLP (n-grams, TF-IDF, POS tagging, NER, topic models, word embeddings), neural models (BiLSTM, seq2seq with attention, BERT) and large language models (FLAN-T5, Qwen2.5 with retrieval). It ends with a Gradio web app.

![LastNighter pipeline](app/static/pipeline.png)

## The web app

The [`app/`](app/) folder is a deployable version of the notebook's web app. It runs on a small free CPU server:

- **Fast:** each feature makes one or two AI calls to an open-source LLM on Groq's free API, instead of running a model locally.
- **Small:** MiniLM and our fine-tuned DistilBERT (96.8% on the TREC test set) are exported to int8 ONNX, so the app needs no PyTorch and uses under 400 MB of memory.
- **Checked:** every AI-written quiz question passes rule filters, a round-trip answer check and near-duplicate removal before a student sees it.
- **Tonight's plan:** after you add your notes the app gives you four steps with time estimates (skim the summary, memorise the flashcards, test yourself, fix your weak spots) and ticks them off as you go. After a quiz it shows your accuracy by topic, so you know what to revise.
- **Ask your notes:** a chatbot you can open from any page. It remembers the conversation, cites the exact sentences it used, suggests follow-up questions, can quiz you, and says so when your notes don't cover something.
- **Shows its work:** a "How it works" page with live numbers for your notes (including how many AI-written questions were thrown away) and our experiment charts.
- **Hand-made front end:** a small FastAPI server and a custom HTML, CSS and JavaScript page, no framework. It works on phones too.
- **Extras:** one-click example notes and flashcards you can download for Anki or Quizlet.

See [`app/README.md`](app/README.md) to run it yourself. The [`Dockerfile`](Dockerfile) builds the app for any container host.

## Files

| File | What it is |
|---|---|
| `LastNighter_NLP_Project_with_outputs.ipynb` | The full notebook, with all outputs (runs on Google Colab) |
| `LastNighter_NLP_Report.pdf` | Project report |
| `LastNighter_NLP_Report.docx` | Project report (Word) |
| `app/` | The deployable web app |

## Running the notebook

Open the notebook in Google Colab, choose a GPU runtime, and use **Runtime > Run all**. The web app link is printed at the end.
