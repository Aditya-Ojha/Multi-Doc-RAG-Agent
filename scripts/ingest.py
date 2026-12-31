import argparse
import logging
import os
from collections.abc import Sequence
from fnmatch import fnmatch
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.logging import configure_logging
from app.embedding.indexer import embed_pending_chunks
from app.embedding.service import create_embedding_service
from app.ingestion.metadata import load_manifest
from app.ingestion.pipeline import ingest_document


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}
LOGGER = logging.getLogger("ingestion")


def discover_documents(
    directory: Path, exclude: Sequence[str] = ()
) -> tuple[Path, ...]:
    return tuple(
        sorted(
            path
            for path in directory.rglob("*")
            if path.is_file()
            and path.suffix.lower() in SUPPORTED_EXTENSIONS
            and not any(fnmatch(path.name, pattern) for pattern in exclude)
        )
    )


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Ingest documents in a directory")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--source", default="public_dataset")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="skip filenames matching this pattern (repeatable)",
    )
    parser.add_argument("--max-tokens", type=int, default=500)
    parser.add_argument("--overlap-tokens", type=int, default=50)
    parser.add_argument(
        "--embed", action="store_true", help="embed new chunks after ingestion"
    )
    args = parser.parse_args()

    if not args.directory.is_dir():
        LOGGER.error("Ingestion directory not found", extra={"fields": {"path": str(args.directory)}})
        return 2

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        LOGGER.error("DATABASE_URL is required")
        return 2

    manifest = load_manifest(args.manifest) if args.manifest else {}
    files = discover_documents(args.directory, args.exclude)
    engine = create_engine(database_url)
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
    exit_code = 0
    if args.embed:
        result = embed_pending_chunks(session_factory, create_embedding_service())
        LOGGER.info(
            "Embedding run complete",
            extra={"fields": {"embedded": result.embedded, "failed": result.failed}},
        )
        exit_code = 1 if result.failed else 0
    engine.dispose()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())