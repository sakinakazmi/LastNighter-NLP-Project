"""Build the files the web app needs, once, before deploying.

1. assets/word_stats.json   - how rare each word is in general text (IDF) and how common it is
                              (for the spell checker). Both come from the SQuAD Wikipedia paragraphs,
                              exactly as in the notebook (sections 5 and 8).
2. assets/question-type/    - DistilBERT fine-tuned on TREC to tell what kind of question a quiz
                              question is (notebook section 13). Test accuracy is printed at the end.

Run from the app folder:  python build/build_assets.py
"""
import json
import os
import re
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from datasets import load_dataset
from sklearn.feature_extraction.text import TfidfVectorizer

SEED = 42
ASSETS = Path(__file__).resolve().parent.parent / "assets"
ASSETS.mkdir(exist_ok=True)

TYPE_CODES = ["ABBR", "DESC", "ENTY", "HUM", "LOC", "NUM"]
TYPE_NAMES = {"ABBR": "Abbreviation", "DESC": "Explain / describe", "ENTY": "Thing / term",
              "HUM": "Who (person or group)", "LOC": "Where (place)", "NUM": "Number / date / amount"}
TYPE_LABELS = [TYPE_NAMES[c] for c in TYPE_CODES]


def build_word_stats():
    squad = load_dataset("rajpurkar/squad")["train"].to_pandas()
    paragraphs = squad.drop_duplicates("context")["context"].tolist()
    idf_vec = TfidfVectorizer(min_df=2).fit(paragraphs)
    idf = {w: round(float(v), 3) for w, v in zip(idf_vec.get_feature_names_out(), idf_vec.idf_)}
    freq = Counter(w for t in paragraphs for w in re.findall(r"[a-z]+", t.lower()))
    freq = {w: c for w, c in freq.items() if c >= 3}          # the spell checker only trusts words seen 3+ times
    out = ASSETS / "word_stats.json"
    out.write_text(json.dumps({"source": f"{len(paragraphs):,} SQuAD paragraphs", "idf": idf, "freq": freq}))
    print(f"word_stats.json: {len(idf):,} IDF words, {len(freq):,} spelling words, {out.stat().st_size / 1e6:.1f} MB")


def train_question_type():
    from datasets import Dataset
    from transformers import (AutoModelForSequenceClassification, AutoTokenizer, DataCollatorWithPadding, Trainer,
                              TrainingArguments)

    trec = load_dataset("SetFit/TREC-QC")
    train, test = trec["train"].to_pandas(), trec["test"].to_pandas()
    for df in (train, test):
        df["label"] = df["label_coarse_original"].map(TYPE_CODES.index)

    name = "distilbert-base-uncased"
    tok = AutoTokenizer.from_pretrained(name)
    tok_fn = lambda b: tok(b["text"], truncation=True, max_length=64)
    hf_train = Dataset.from_pandas(train[["text", "label"]], preserve_index=False).map(tok_fn, batched=True)
    hf_test = Dataset.from_pandas(test[["text", "label"]], preserve_index=False).map(tok_fn, batched=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        name, num_labels=6, id2label=dict(enumerate(TYPE_LABELS)), label2id={n: i for i, n in enumerate(TYPE_LABELS)})
    args = TrainingArguments(output_dir="/tmp/qtype-run", num_train_epochs=3, learning_rate=5e-5, weight_decay=0.01,
                             per_device_train_batch_size=32, per_device_eval_batch_size=128, warmup_steps=30,
                             logging_steps=50, save_strategy="no", report_to="none", seed=SEED)
    trainer = Trainer(model=model, args=args, train_dataset=hf_train, data_collator=DataCollatorWithPadding(tok))
    start = time.time()
    trainer.train()
    preds = trainer.predict(hf_test).predictions.argmax(-1)
    acc = float(np.mean(preds == test["label"].to_numpy()))
    print(f"Fine-tuned on {len(hf_train):,} questions in {time.time() - start:.0f}s. TREC test accuracy: {acc:.3f}")
    out = ASSETS / "question-type"
    model.save_pretrained(out)
    tok.save_pretrained(out)
    (out / "metrics.json").write_text(json.dumps({"trec_test_accuracy": round(acc, 4), "test_questions": len(test),
                                                  "train_questions": len(train), "epochs": 3}))
    print("Saved to", out)


if __name__ == "__main__":
    torch.manual_seed(SEED)
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    build_word_stats()
    train_question_type()
