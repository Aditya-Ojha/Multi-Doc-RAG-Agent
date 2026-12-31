import argparse
import logging
import os
import sys

from app.core.logging import configure_logging
from app.db.database import get_session_factory
from app.embedding.service import create_embedding_service
from app.retrieval.dense import dense_search

LOGGER = logging.getLogger("search")


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Semantic search over chunks")
    parser.add_argument("query")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    if not os.environ.get("DATABASE_URL"):
        LOGGER.error("DATABASE_URL is required")
        return 2

    # Windows consoles may not be able to print every character in a PDF.
    sys.stdout.reconfigure(errors="replace")
    with get_session_factory()() as session:
        results = dense_search(
            session, create_embedding_service(), args.query, top_k=args.top_k
        )

    for rank, result in enumerate(results, start=1):
        preview = " ".join(result.content.split())[:300]
        print(
            f"{rank}. score={result.score:.3f} {result.filename} "
            f"pages={result.page_start}-{result.page_end} {result.chunk_id}\n"
            f"   section: {result.section}\n"
            f"   {preview}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
