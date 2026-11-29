"""TEST-ONLY stand-in embedder. NOT a language model. NEVER a production embedder.

It exists to test the ChromaDB plumbing (indexing, storage, nearest-neighbour search, fallback, logging) in environments that
cannot download multilingual-e5-small. It hashes character 3-grams into a fixed-size vector, so it only "understands" spelling
overlap. Passing tests that use it prove the PLUMBING works; they say nothing about semantic quality, Urdu or Roman Urdu
understanding. Those are checked only by tests/test_rag_real_model.py, which needs the genuine model.

Isolation, enforced in three ways:
  1. it lives under tests/, outside the `app` package, so production code cannot import it;
  2. TEST_ONLY = True, and app.rag.retrieve refuses any TEST_ONLY embedder when pytest is not running;
  3. its name is deliberately not the production model id, so an index built with it is never accepted as a real-model index.
"""
import hashlib
import math
import re

DIM = 256


class StandInEmbedder:
    TEST_ONLY = True
    name = "TEST-ONLY-STANDIN-NOT-A-REAL-MODEL"

    def __init__(self):
        self.passage_calls: list[list[str]] = []
        self.query_calls: list[list[str]] = []

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * DIM
        for word in re.findall(r"[\w\u0600-\u06ff]+", text.lower()):
            padded = f" {word} "
            for i in range(max(1, len(padded) - 2)):
                gram = padded[i:i + 3]
                vector[int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16) % DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]

    def embed_queries(self, texts):
        self.query_calls.append(list(texts))
        return [self._vector(t) for t in texts]

    def embed_passages(self, texts):
        self.passage_calls.append(list(texts))
        return [self._vector(t) for t in texts]


class BrokenEmbedder(StandInEmbedder):
    """Simulates the model failing at query time (for the runtime-fallback tests)."""

    name = "TEST-ONLY-BROKEN-EMBEDDER"

    def embed_queries(self, texts):
        self.query_calls.append(list(texts))
        raise OSError("simulated: model files not found")
