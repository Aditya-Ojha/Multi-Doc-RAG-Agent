from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Chunk as StoredChunk
from app.db.models import Document
from app.ingestion.chunker import chunk_document
from app.ingestion.metadata import file_sha256
from app.ingestion.parser import parse_document


@dataclass(frozen=True)
class IngestionResult:
    document: Document
    created: bool
    chunk_count: int


def _find_existing(session: Session, file_hash: str) -> Document | None:
    return session.scalar(select(Document).where(Document.file_hash == file_hash))


def _result(document: Document, *, created: bool) -> IngestionResult:
    return IngestionResult(
        document=document,
        created=created,
        chunk_count=len(document.chunks),
    )


def ingest_document(
    path: str | Path,
    session: Session,
    *,
    source: str = "local_file",
    catalog: Mapping[str, str] | None = None,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> IngestionResult:
    """Parse and persist a document once per byte-identical file.

    The session must not have an active transaction. A repeated file hash
    returns the existing document and chunks without parsing or inserting.
    """
    path = Path(path)
    file_hash = file_sha256(path)

    try:
        with session.begin():
            existing = _find_existing(session, file_hash)
            if existing is not None:
                return _result(existing, created=False)

            parsed = parse_document(path, source=source, catalog=catalog)
            metadata = parsed.metadata
            if metadata.file_hash != file_hash:
                raise RuntimeError("Document changed during ingestion; retry it.")
            chunks = chunk_document(
                parsed,
                max_tokens=max_tokens,
                overlap_tokens=overlap_tokens,
            )
            document = Document(
                document_id=metadata.document_id,
                file_hash=metadata.file_hash,
                filename=metadata.filename,
                title=metadata.title,
                author=metadata.author,
                doc_type=metadata.doc_type,
                published_date=metadata.published_date,
                source=metadata.source,
                source_url=metadata.source_url,
                file_type=parsed.file_type,
                page_count=metadata.page_count,
            )
            document.chunks = [
                StoredChunk(
                    document_id=metadata.document_id,
                    chunk_id=chunk.chunk_id,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    section=chunk.section,
                    token_count=chunk.token_count,
                )
                for chunk in chunks
            ]
            session.add(document)
            session.flush()
            return _result(document, created=True)
    except IntegrityError:
        with session.begin():
            existing = _find_existing(session, file_hash)
            if existing is not None:
                return _result(existing, created=False)
        raise