import argparse
import logging
import os

from app.core.logging import configure_logging
from app.db.database import get_session_factory
from app.embedding.indexer import embed_pending_chunks
from app.embedding.service import create_embedding_service

LOGGER = logging.getLogger("embedding")


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Embed stored document chunks")
    parser.add_argument(
        "--force", action="store_true", help="re-embed chunks that already have one"
    )
    args = parser.parse_args()

    if not os.environ.get("DATABASE_URL"):
        LOGGER.error("DATABASE_URL is required")
        return 2

    result = embed_pending_chunks(
        get_session_factory(), create_embedding_service(), force=args.force
    )
    LOGGER.info(
        "Embedding run complete",
        extra={
            "fields": {
                "embedded": result.embedded,
                "failed": result.failed,
                "aborted": result.aborted,
            }
        },
    )
    return 1 if result.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
