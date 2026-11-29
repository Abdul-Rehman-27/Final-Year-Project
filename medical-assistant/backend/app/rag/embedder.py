"""The production embedder: intfloat/multilingual-e5-small (384 dimensions, 100+ languages including Urdu).

E5 models are trained with prefixes, so every text MUST be prefixed: "query: " for what the patient typed and
"passage: " for knowledge-base text. The prefixes are added here, once, so callers always pass the raw text.

The model loads lazily on first use. At runtime it is loaded from the local Hugging Face cache only (no surprise
download in the middle of a patient's chat). `python -m app.rag.index` is the step that downloads it.

Environment (all optional):
  E5_MODEL_PATH       directory holding a downloaded copy of the model (for offline machines)
  E5_ALLOW_DOWNLOAD   1 = allow downloading from Hugging Face (the indexing command turns this on itself)
  E5_DEVICE           cpu (default) | cuda | mps
"""
import os
import threading

MODEL_ID = "intfloat/multilingual-e5-small"
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


class E5Embedder:
    """The ONLY embedder production code uses. Anything with TEST_ONLY = True is refused outside pytest."""

    TEST_ONLY = False
    name = MODEL_ID

    def __init__(self, model_id: str = MODEL_ID, model_path: str | None = None, allow_download: bool | None = None, device: str | None = None):
        self.model_id = model_id
        self.model_path = model_path or os.environ.get("E5_MODEL_PATH") or None
        self.allow_download = allow_download if allow_download is not None else os.environ.get("E5_ALLOW_DOWNLOAD", "0") == "1"
        self.device = device or os.environ.get("E5_DEVICE", "cpu")
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer  # imported lazily: heavy, and optional for the fallback path

                self._model = SentenceTransformer(self.model_path or self.model_id, device=self.device, local_files_only=not self.allow_download)
        return self._model

    def ensure_loaded(self) -> None:
        """Load the model now (raises if it is unavailable), so callers can fail before touching any storage."""
        self._load()

    def _encode(self, prefixed: list[str]) -> list[list[float]]:
        vectors = self._load().encode(prefixed, normalize_embeddings=True, batch_size=32, show_progress_bar=False, convert_to_numpy=True)
        return [[float(x) for x in vector] for vector in vectors]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self._encode([QUERY_PREFIX + text for text in texts])

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([PASSAGE_PREFIX + text for text in texts])
