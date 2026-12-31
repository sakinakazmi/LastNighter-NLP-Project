"""Export MiniLM and our fine-tuned DistilBERT to small int8 ONNX files, so the app runs without PyTorch.

Run after build_assets.py, from the app folder:  python build/export_onnx.py
"""
import json
import shutil
from pathlib import Path

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

ASSETS = Path(__file__).resolve().parent.parent / "assets"


class Pooled(torch.nn.Module):
    """MiniLM + mean pooling + normalisation, exactly what sentence-transformers does for all-MiniLM-L6-v2."""
    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, input_ids, attention_mask, token_type_ids):
        h = self.m(input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(h.dtype)
        v = (h * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
        return torch.nn.functional.normalize(v, p=2, dim=1)


class Logits(torch.nn.Module):
    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, input_ids, attention_mask):
        return self.m(input_ids=input_ids, attention_mask=attention_mask).logits


def export(module, tok, names, out_dir, extra=None, quant=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    enc = tok(["a short example sentence", "another one that is a little longer than the first"], padding=True,
              return_tensors="pt")
    args = tuple(enc[n] for n in names)
    axes = {n: {0: "batch", 1: "seq"} for n in names}
    axes["output"] = {0: "batch"}
    raw = out_dir / "model-fp32.onnx"
    torch.onnx.export(module.eval(), args, raw, input_names=list(names), output_names=["output"],
                      dynamic_axes=axes, opset_version=17, dynamo=False)
    quantize_dynamic(raw, out_dir / "model.onnx", **(quant or {"weight_type": QuantType.QInt8}))
    raw.unlink()
    tok.save_pretrained(out_dir)
    for f in out_dir.iterdir():                     # keep only what the app reads
        if f.name not in ("model.onnx", "tokenizer.json"):
            f.unlink() if f.is_file() else shutil.rmtree(f)
    if extra:
        (out_dir / "info.json").write_text(json.dumps(extra))
    print(out_dir, f"{(out_dir / 'model.onnx').stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    name = "sentence-transformers/all-MiniLM-L6-v2"
    export(Pooled(AutoModel.from_pretrained(name)), AutoTokenizer.from_pretrained(name),
           ("input_ids", "attention_mask", "token_type_ids"), ASSETS / "onnx/minilm",
           quant={"per_channel": True, "weight_type": QuantType.QUInt8})   # 0.993 cosine to the original

    src = ASSETS / "question-type"
    clf = AutoModelForSequenceClassification.from_pretrained(src)
    labels = [clf.config.id2label[i] for i in range(clf.config.num_labels)]
    metrics = json.loads((src / "metrics.json").read_text())
    export(Logits(clf), AutoTokenizer.from_pretrained(src), ("input_ids", "attention_mask"), ASSETS / "onnx/qtype",
           extra={"labels": labels, **metrics})
