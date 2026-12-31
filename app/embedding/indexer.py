"""Generate and store embeddings for chunks that do not have a current one."""

import logging
from dataclasses import dataclass
from functools import partial

from sqlalchemy import or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Chunk
from app.embedding.service import EmbeddingService, retry_call

LOGGER = logging.getLogger(__name__)

MAX_CONSECUTIVE_FAILURES = 3


@dataclass(frozen=True)
class IndexingResult:
    embedded: int
    failed: int
    aborted: bool = False


def embedding_text(section: str | None, content: str) -> str:
    """Include the section breadcrumb so headings count towards relevance."""
    return f"{section}\n\n{content}" if section else content


def _store(session_factory: sessionmaker[Session], rows: list[dict]) -> None:
    with session_factory.begin() as session:
        session.execute(update(Chunk), rows)


def embed_pending_chunks(
    session_factory: sessionmaker[Session],
    service: EmbeddingService,
    *,
    force: bool = False,
) -> IndexingResult:
    """Embed chunks batch by batch, committing each batch.

    An interrupted or partly failed run can simply be repeated: only chunks
    without an embedding from the current model are selected. `force` re-embeds
    everything.
    """
    embedded = failed = consecutive_failures = 0
    last_id = 0
    while True:
        statement = (
            select(Chunk.id, Chunk.section, Chunk.content)
            .where(Chunk.id > last_id)
            .order_by(Chunk.id)
            .limit(service.batch_size)
        )
        if not force:
            statement = statement.where(
                or_(
                    Chunk.embedding.is_(None),
                    Chunk.embedding_model.is_distinct_from(service.model_name),
                )
            )
        with session_factory() as session:
            batch = session.execute(statement).all()
        if not batch:
            break
        last_id = batch[-1].id

        try:
            vectors = service.embed_documents(
                [embedding_text(row.section, row.content) for row in batch]
            )
            updates = [
                {
                    "id": row.id,
                    "embedding": vector,
                    "embedding_model": service.model_name,
                }
                for row, vector in zip(batch, vectors, strict=True)
            ]
            retry_call(
                partial(_store, session_factory, updates),
                max_retries=service.max_retries,
                retry_on=(OperationalError,),
                delay=service.retry_delay,
            )
        except Exception as exc:  # noqa: BLE001 - one bad batch must not end the run
            failed += len(batch)
            consecutive_failures += 1
            # Tracebacks of database errors would include chunk text.
            LOGGER.error(
                "Failed to embed batch",
                extra={
                    "fields": {
                        "first_chunk": batch[0].id,
                        "last_chunk": batch[-1].id,
                        "error": type(exc).__name__,
                    }
                },
            )
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                LOGGER.error("Stopping after repeated batch failures")
                return IndexingResult(embedded, failed, aborted=True)
            continue

        consecutive_failures = 0
        embedded += len(batch)
        LOGGER.info("Embedded chunks", extra={"fields": {"total": embedded}})

    return IndexingResult(embedded, failed)
