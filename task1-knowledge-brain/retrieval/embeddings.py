"""
Embeddings backend.

Two implementations behind one interface (`Embedder.encode`), chosen by
config.settings.embedding_backend, so EVALS.md's "semantic vs keyword vs
hybrid" comparison (capstone Step 1.7) is a real, re-runnable experiment and
not a claim:

  - "tfidf": a char-ngram + word TF-IDF vectorizer (scikit-learn). Runs
    anywhere, no model download, no GPU, no network -- this is the default
    so the whole project runs with one command on a bare machine. It is a
    *lexical* embedding: it is good at matching shared vocabulary and poor
    at synonyms ("cancel my plan" vs "end my subscription").
  - "sentence-transformers": a real dense sentence embedding model
    (all-MiniLM-L6-v2 by default). Better at synonyms and paraphrase, at the
    cost of a one-time model download and more CPU per query. Enable with
    EMBEDDING_BACKEND=sentence-transformers once you have normal network
    access (this sandbox's allowlist blocks the Hugging Face download, which
    is why it isn't the default here -- see README).

Both expose the same `encode(list[str]) -> np.ndarray[float32]` contract, so
retrieval/vector_store.py and retrieval/hybrid_search.py never need to know
which one is active.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np

from config import settings


class Embedder(ABC):
    name: str

    @abstractmethod
    def fit(self, corpus: list[str]) -> None: ...

    @abstractmethod
    def encode(self, texts: list[str]) -> np.ndarray: ...

    @abstractmethod
    def save(self, path: Path) -> None: ...

    @abstractmethod
    def load(self, path: Path) -> bool: ...


class TfidfEmbedder(Embedder):
    """Lexical embedding. Deliberately simple: this is the part of the system
    a non-ML reviewer can fully audit in the live review in under a minute."""

    name = "tfidf"

    def __init__(self) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self._vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            max_features=20000,
            sublinear_tf=True,
            stop_words="english",
        )
        self._fitted = False

    def fit(self, corpus: list[str]) -> None:
        self._vectorizer.fit(corpus)
        self._fitted = True

    def encode(self, texts: list[str]) -> np.ndarray:
        if not self._fitted:
            raise RuntimeError("TfidfEmbedder.fit() must run before encode()")
        matrix = self._vectorizer.transform(texts)
        return matrix.toarray().astype(np.float32)

    def save(self, path: Path) -> None:
        import pickle

        path.write_bytes(pickle.dumps(self._vectorizer))

    def load(self, path: Path) -> bool:
        import pickle

        if not path.exists():
            return False
        self._vectorizer = pickle.loads(path.read_bytes())
        self._fitted = True
        return True


class SentenceTransformerEmbedder(Embedder):
    """Dense semantic embedding. Requires `pip install sentence-transformers`
    and (on first run) network access to download the model weights."""

    name = "sentence-transformers"

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer  # optional dep

        self._model = SentenceTransformer(model_name)

    def fit(self, corpus: list[str]) -> None:
        return  # pretrained model, nothing to fit

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self._model.encode(texts, normalize_embeddings=True), dtype=np.float32)

    def save(self, path: Path) -> None:
        return  # nothing to persist beyond the model name itself

    def load(self, path: Path) -> bool:
        return True


def get_embedder() -> Embedder:
    if settings.embedding_backend == "sentence-transformers":
        return SentenceTransformerEmbedder()
    return TfidfEmbedder()
