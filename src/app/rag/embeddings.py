"""Embeddings locais (sentence-transformers) — zero custo por chamada, PT-BR aware."""
from functools import lru_cache

import numpy as np

from app.config import get_settings


@lru_cache(maxsize=2)
def _encoder(model_name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def embed(texts: list[str]) -> np.ndarray:
    s = get_settings()
    vecs = _encoder(s.embedding_model).encode(
        texts, normalize_embeddings=True, show_progress_bar=False
    )
    return np.asarray(vecs, dtype="float32")


def embed_one(text: str) -> list[float]:
    return embed([text])[0].tolist()
