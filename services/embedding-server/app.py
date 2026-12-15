"""Máy chủ embedding nhẹ, tương thích OpenAI /v1/embeddings (384 chiều).

Dùng ONNX Runtime + tokenizer của sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2.
Thay cho vllm-embedding khi Docker Desktop không đủ RAM >= 12 GiB (xem docs/SERVICES.md).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI
from pydantic import BaseModel
from tokenizers import Tokenizer

MODEL_DIR = Path(os.getenv("EMBEDDING_MODEL_DIR", "/models/paraphrase-multilingual-MiniLM-L12-v2"))
MODEL_NAME = os.getenv("EMBEDDING_MODEL", "embed")


class EmbedRequest(BaseModel):
    model: str = MODEL_NAME
    input: str | list[str]


def load() -> tuple[ort.InferenceSession, Tokenizer]:
    options = ort.SessionOptions()
    options.intra_op_num_threads = int(os.getenv("ORT_THREADS", "4"))
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(MODEL_DIR / "onnx" / "model.onnx"), sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    return session, tokenizer


session, tokenizer = load()


def embed(texts: list[str]) -> list[list[float]]:
    encodings = tokenizer.encode_batch(texts)
    pad_id = tokenizer.token_to_id("<pad>")
    if pad_id is None:
        pad_id = 0
    width = max(len(e.ids) for e in encodings)
    ids = np.full((len(encodings), width), pad_id, dtype=np.int64)
    mask = np.zeros((len(encodings), width), dtype=np.int64)
    types = np.zeros((len(encodings), width), dtype=np.int64)
    for row, encoding in enumerate(encodings):
        n = len(encoding.ids)
        ids[row, :n] = encoding.ids
        mask[row, :n] = encoding.attention_mask
        types[row, :n] = encoding.type_ids
    names = {item.name: item.type for item in session.get_inputs()}
    feeds: dict[str, Any] = {}
    for name in names:
        if "input_ids" in name:
            feeds[name] = ids
        elif "attention_mask" in name:
            feeds[name] = mask
        elif "token_type_ids" in name:
            feeds[name] = types
    outputs = session.run(None, feeds)
    output_names = [item.name for item in session.get_outputs()]
    raw = outputs[0]
    if raw.ndim == 3:
        weights = mask[:, :, None].astype(np.float32)
        vector = (raw.astype(np.float32) * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
    else:
        vector = raw.astype(np.float32)
    norms = np.linalg.norm(vector, axis=1, keepdims=True)
    vector = vector / np.clip(norms, 1e-12, None)
    if vector.shape[1] != 384:
        raise ValueError(f"expected 384 dims, got {vector.shape[1]} ({output_names})")
    return vector.tolist()


app = FastAPI()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models")
def models() -> dict[str, Any]:
    return {"object": "list", "data": [{"id": MODEL_NAME, "object": "model", "owned_by": "local"}]}


@app.post("/v1/embeddings")
def embeddings(body: EmbedRequest) -> dict[str, Any]:
    texts = [body.input] if isinstance(body.input, str) else body.input
    vectors = embed(texts)
    tokens = sum(len(e.ids) for e in tokenizer.encode_batch(texts))
    return {
        "object": "list",
        "data": [
            {"object": "embedding", "index": i, "embedding": vector}
            for i, vector in enumerate(vectors)
        ],
        "model": body.model,
        "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
    }
