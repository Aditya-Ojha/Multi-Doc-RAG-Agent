import os
from dataclasses import dataclass

EMBEDDING_MODEL = "BAAI/bge-base-en-v1.5"
# Must match the vector column created by the migrations.
EMBEDDING_DIMENSION = 768


@dataclass(frozen=True)
class EmbeddingSettings:
    device: str | None = None
    batch_size: int = 32
    max_retries: int = 3

    @classmethod
    def from_env(cls) -> "EmbeddingSettings":
        return cls(
            device=os.environ.get("EMBEDDING_DEVICE") or None,
            batch_size=int(os.environ.get("EMBEDDING_BATCH_SIZE") or cls.batch_size),
            max_retries=int(os.environ.get("EMBEDDING_MAX_RETRIES") or cls.max_retries),
        )
