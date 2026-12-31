"""Turn text into normalized embedding vectors, in batches and with retries."""

import logging
import math
import threading
import time
from collections.abc import Callable, Sequence
from typing import Protocol

from app.core.config import EMBEDDING_DIMENSION, EMBEDDING_MODEL, EmbeddingSettings

LOGGER = logging.getLogger(__name__)

# Covers torch/CUDA errors (RuntimeError) and model download or file errors (OSError).
TRANSIENT_ERRORS = (RuntimeError, OSError, MemoryError)


class Encoder(Protocol):
    model_name: str
    dimension: int
    query_prefix: str

    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


def split_windows(word_ids: Sequence[int], limit: int) -> list[tuple[int, int]]:
    """Split token positions into ranges of at most `limit`, between words."""
    windows: list[tuple[int, int]] = []
    start = 0
    while start < len(word_ids):
        end = min(start + limit, len(word_ids))
        cut = end
        while start < cut < len(word_ids) and word_ids[cut] == word_ids[cut - 1]:
            cut -= 1
        if cut > start:
            end = cut
        windows.append((start, end))
        start = end
    return windows


def pool_vectors(
    vectors: Sequence[Sequence[float]], weights: Sequence[int]
) -> list[float]:
    """Return the unit-length weighted mean of the vectors."""
    mean = [
        sum(value * weight for value, weight in zip(column, weights))
        for column in zip(*vectors)
    ]
    norm = math.sqrt(sum(value * value for value in mean))
    return [value / norm for value in mean] if norm else mean


class SentenceTransformerEncoder:
    """Local BGE model. Texts over the model's input limit are not truncated:
    they are encoded in windows and the window vectors are averaged.
    """

    model_name = EMBEDDING_MODEL
    dimension = EMBEDDING_DIMENSION
    query_prefix = "Represent this sentence for searching relevant passages: "

    def __init__(self, *, device: str | None = None, batch_size: int = 32) -> None:
        self._device = device
        self._batch_size = batch_size
        self._model = None
        # The fast tokenizer is not safe to share between concurrent requests.
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name, device=self._device)
            LOGGER.info(
                "Loaded embedding model",
                extra={
                    "fields": {
                        "model": self.model_name,
                        "device": str(self._model.device),
                    }
                },
            )
        return self._model

    def _windows(self, text: str) -> list[tuple[str, int]]:
        tokenizer = self._model.tokenizer
        limit = self._model.max_seq_length - tokenizer.num_special_tokens_to_add()
        encoded = tokenizer(
            text,
            add_special_tokens=False,
            return_offsets_mapping=True,
            verbose=False,
        )
        offsets = encoded["offset_mapping"]
        if len(offsets) <= limit:
            return [(text, max(1, len(offsets)))]
        return [
            (text[offsets[start][0] : offsets[end - 1][1]], end - start)
            for start, end in split_windows(encoded.word_ids(), limit)
        ]

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        with self._lock:
            model = self._load()
            windows = [self._windows(text) for text in texts]
            encoded = model.encode(
                [window for group in windows for window, _ in group],
                batch_size=self._batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            ).tolist()

        vectors: list[list[float]] = []
        position = 0
        for group in windows:
            part = encoded[position : position + len(group)]
            position += len(group)
            vectors.append(
                part[0]
                if len(group) == 1
                else pool_vectors(part, [weight for _, weight in group])
            )
        return vectors


def retry_call[T](
    operation: Callable[[], T],
    *,
    max_retries: int,
    retry_on: tuple[type[BaseException], ...],
    delay: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call `operation`, retrying listed errors with exponential backoff."""
    for attempt in range(max_retries):
        try:
            return operation()
        except retry_on as exc:
            LOGGER.warning(
                "Operation failed; retrying",
                extra={
                    "fields": {"attempt": attempt + 1, "error": type(exc).__name__}
                },
            )
            sleep(delay * 2**attempt)
    return operation()


class EmbeddingService:
    def __init__(
        self,
        encoder: Encoder,
        *,
        batch_size: int = 32,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self.encoder = encoder
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self._sleep = sleep

    @property
    def model_name(self) -> str:
        return self.encoder.model_name

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            vectors.extend(self._embed_batch(texts[start : start + self.batch_size]))
        return vectors

    def embed_query(self, query: str) -> list[float]:
        return self._embed_batch([self.encoder.query_prefix + query])[0]

    def _embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        try:
            vectors = retry_call(
                lambda: self.encoder.encode(texts),
                max_retries=self.max_retries,
                retry_on=TRANSIENT_ERRORS,
                delay=self.retry_delay,
                sleep=self._sleep,
            )
        except (RuntimeError, MemoryError) as exc:
            out_of_memory = isinstance(exc, MemoryError) or (
                "out of memory" in str(exc).lower()
            )
            if not out_of_memory or len(texts) == 1:
                raise
            middle = len(texts) // 2
            LOGGER.warning(
                "Out of memory; splitting embedding batch",
                extra={"fields": {"batch_size": len(texts)}},
            )
            return [
                *self._embed_batch(texts[:middle]),
                *self._embed_batch(texts[middle:]),
            ]

        if len(vectors) != len(texts):
            raise ValueError("Encoder returned the wrong number of vectors")
        for vector in vectors:
            if len(vector) != self.encoder.dimension:
                raise ValueError(
                    f"Expected {self.encoder.dimension} dimensions, got {len(vector)}"
                )
            if not all(map(math.isfinite, vector)):
                raise ValueError("Encoder returned a non-finite value")
        return vectors


def create_embedding_service(
    settings: EmbeddingSettings | None = None,
) -> EmbeddingService:
    settings = settings or EmbeddingSettings.from_env()
    return EmbeddingService(
        SentenceTransformerEncoder(
            device=settings.device, batch_size=settings.batch_size
        ),
        batch_size=settings.batch_size,
        max_retries=settings.max_retries,
    )
