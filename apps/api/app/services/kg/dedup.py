import numpy as np

from ..embeddings import embed_text


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def should_merge(a: str, b: str, threshold: float = 0.93) -> bool:
    va, vb = embed_text(a), embed_text(b)
    return cosine(va, vb) >= threshold
