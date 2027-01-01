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
- **Hand-made front end:** a small FastAPI server and a custom HTML, CSS and JavaScript page, with flip flashcards, a scored quiz and a chat for questions. It works on phones too.
- **Extras:** one-click example notes, flashcards you can download for Anki or Quizlet, and a "How it works" tab.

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
