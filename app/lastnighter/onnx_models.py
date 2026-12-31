"""MiniLM sentence embeddings and our DistilBERT question-type classifier, run with ONNX Runtime.

Both models were exported from PyTorch and compressed to int8 by build/export_onnx.py, so the app needs
no PyTorch and fits in a small (512 MB) free server.
"""
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ONNX = Path(__file__).resolve().parent.parent / "assets" / "onnx"


def _session(path):
    so = ort.SessionOptions()
    so.intra_op_num_threads = 2
    so.enable_cpu_mem_arena = False          # lower memory use on a small server
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])


def _tokenizer(path, max_length):
    tok = Tokenizer.from_file(str(path))
    tok.enable_truncation(max_length=max_length)
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    return tok


class Embedder:
    """all-MiniLM-L6-v2: turns sentences into normalised 384-number vectors (same API as sentence-transformers)."""
    def __init__(self, folder=ONNX / "minilm", batch_size=32):
        self.tok = _tokenizer(folder / "tokenizer.json", 256)
        self.sess = _session(folder / "model.onnx")
        self.batch_size = batch_size

    def encode(self, sentences, normalize_embeddings=True, show_progress_bar=False, **_):
        if isinstance(sentences, str):
            sentences = [sentences]
        if not sentences:
            return np.zeros((0, 384), dtype=np.float32)
        out = []
        for i in range(0, len(sentences), self.batch_size):
            enc = self.tok.encode_batch(list(sentences[i:i + self.batch_size]))
            feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
                    "token_type_ids": np.array([e.type_ids for e in enc], dtype=np.int64)}
            out.append(self.sess.run(None, feed)[0])
        return np.vstack(out).astype(np.float32)        # already normalised inside the model


class QuestionTypeClassifier:
    """DistilBERT fine-tuned on TREC: which of 6 types a question is (who, where, number, thing, ...)."""
    def __init__(self, folder=ONNX / "qtype"):
        info = json.loads((folder / "info.json").read_text())
        self.labels = info["labels"]
        self.accuracy = info.get("trec_test_accuracy")
        self.tok = _tokenizer(folder / "tokenizer.json", 64)
        self.sess = _session(folder / "model.onnx")

    def __call__(self, questions):
        if not questions:
            return []
        enc = self.tok.encode_batch(list(questions))
        feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
        return [self.labels[i] for i in self.sess.run(None, feed)[0].argmax(-1)]
