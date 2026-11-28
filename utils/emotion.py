"""Emotion a message reads as, from an int8 ONNX export of the Beatrice model (cardiffnlp roberta fine-tuned on 16 sprite labels)"""

import json
from functools import cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

# Made by akane_playground's export_emotion_model.py; gitignored, so it's copied to the server by hand
MODEL_DIR = Path(__file__).resolve().parents[1] / "assets" / "models" / "emotion"
# Below this the model is unsure and the line reads as neutral; higher cutoffs start dropping right answers
MIN_CONFIDENCE = 0.4


@cache
def model() -> tuple[ort.InferenceSession, Tokenizer, list[str]]:
    """Session, tokenizer and labels, loaded on first use (~210 MB) and kept"""
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(MODEL_DIR / "model.onnx"), options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tokenizer.enable_truncation(512)
    return session, tokenizer, json.loads((MODEL_DIR / "labels.json").read_text())


def classify(text: str) -> str:
    """The emotion label `text` scores highest on, e.g. "warai", or "def" (neutral) when no label is confident"""
    session, tokenizer, labels = model()
    encoding = tokenizer.encode(text.strip() or ".")
    feeds = {
        "input_ids": np.array([encoding.ids], dtype=np.int64),
        "attention_mask": np.array([encoding.attention_mask], dtype=np.int64),
    }
    logits = session.run(["logits"], feeds)[0][0]
    probabilities = np.exp(logits - logits.max())
    probabilities /= probabilities.sum()
    top = int(probabilities.argmax())
    return labels[top] if probabilities[top] >= MIN_CONFIDENCE else "def"
