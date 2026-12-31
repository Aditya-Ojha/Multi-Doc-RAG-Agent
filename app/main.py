import argparse
import logging

from fastapi import FastAPI

from app.api.search import router as search_router
from app.core.logging import configure_logging

app = FastAPI()
app.include_router(search_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="multi-doc-rag",
        description="Multi-Document RAG command-line interface",
    )
    parser.parse_args()
    configure_logging()
    logging.getLogger(__name__).info("CLI started")
    print("Multi-Doc RAG CLI")


if __name__ == "__main__":
    main()
