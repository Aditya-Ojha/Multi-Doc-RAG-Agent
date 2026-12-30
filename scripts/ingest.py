import argparse
import logging
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.logging import configure_logging
from app.db.models import Base
from app.ingestion.metadata import load_manifest
from app.ingestion.pipeline import ingest_document


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}
LOGGER = logging.getLogger("ingestion")


def discover_documents(directory: Path) -> tuple[Path, ...]:
    return tuple(
        sorted(
            path
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        )
    )


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Ingest documents in a directory")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--source", default="public_dataset")
    parser.add_argument("--max-tokens", type=int, default=500)
    parser.add_argument("--overlap-tokens", type=int, default=50)
    args = parser.parse_args()

    if not args.directory.is_dir():
        LOGGER.error("Ingestion directory not found", extra={"fields": {"path": str(args.directory)}})
        return 2

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        LOGGER.error("DATABASE_URL is required")
        return 2

    manifest = load_manifest(args.manifest) if args.manifest else {}
    files = discover_documents(args.directory)
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    created = 0
    duplicate = 0
    failed = 0
    for path in files:
        try:
            with session_factory() as session:
                result = ingest_document(
                    path,
                    session,
                    source=args.source,
                    catalog=manifest.get(path.name),
                    max_tokens=args.max_tokens,
                    overlap_tokens=args.overlap_tokens,
                )
            if result.created:
                created += 1
            else:
                duplicate += 1
        except Exception as exc:
            failed += 1
            LOGGER.exception(
                "Failed to ingest document",
                extra={
                    "fields": {
                        "path": str(path),
                        "filename": path.name,
                        "error": type(exc).__name__,
                    }
                },
            )

    LOGGER.info(
        "Document ingestion batch complete",
        extra={
            "fields": {
                "files": len(files),
                "created": created,
                "duplicates": duplicate,
                "failed": failed,
            }
        },
    )
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())