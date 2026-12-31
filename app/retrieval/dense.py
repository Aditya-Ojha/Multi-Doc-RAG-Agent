"""Semantic search over chunk embeddings using cosine similarity."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document
from app.embedding.service import EmbeddingService

MAX_TOP_K = 100


@dataclass(frozen=True)
class SearchResult:
    document_id: str
    chunk_id: str
    title: str
    filename: str | None
    section: str | None
    page_start: int | None
    page_end: int | None
    content: str
    score: float


def dense_search(
    session: Session,
    service: EmbeddingService,
    query: str,
    *,
    top_k: int = 5,
    document_ids: Sequence[str] | None = None,
) -> list[SearchResult]:
    """Return the `top_k` chunks closest in meaning to `query`, best first."""
    query = query.strip()
    if not query:
        raise ValueError("query cannot be empty")
    if not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}")

    vector = service.embed_query(query)

    # Transaction-local HNSW settings. Iterative scans keep filtered searches
    # from returning fewer than top_k rows.
    session.execute(
        select(
            func.set_config("hnsw.ef_search", str(max(100, top_k * 2)), True),
            func.set_config("hnsw.iterative_scan", "strict_order", True),
        )
    )

    distance = Chunk.embedding.cosine_distance(vector)
    statement = (
        select(
            Chunk.document_id,
            Chunk.chunk_id,
            Document.title,
            Document.filename,
            Chunk.section,
            Chunk.page_start,
            Chunk.page_end,
            Chunk.content,
            (1 - distance).label("score"),
        )
        .join(Document, Document.document_id == Chunk.document_id)
        .where(
            Chunk.embedding.is_not(None),
            Chunk.embedding_model == service.model_name,
        )
        .order_by(distance)
        .limit(top_k)
    )
    if document_ids:
        statement = statement.where(Chunk.document_id.in_(document_ids))

    return [SearchResult(**row._mapping) for row in session.execute(statement)]
