from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.models import Base, Chunk, Document
from app.ingestion.pipeline import ingest_document


def test_identical_upload_reuses_document_and_chunks(tmp_path):
    first_path = tmp_path / "guide.md"
    second_path = tmp_path / "renamed-guide.md"
    content = "# Guide\n\nThe same content is uploaded twice.\n"
    first_path.write_text(content)
    second_path.write_text(content)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        first = ingest_document(
            first_path, session, max_tokens=20, overlap_tokens=0
        )
        second = ingest_document(
            second_path, session, max_tokens=20, overlap_tokens=0
        )

        assert first.created is True
        assert second.created is False
        assert second.document.document_id == first.document.document_id
        assert second.chunk_count == first.chunk_count
        assert session.scalar(select(func.count()).select_from(Document)) == 1
        assert session.scalar(select(func.count()).select_from(Chunk)) == first.chunk_count
