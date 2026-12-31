from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.embedding.service import EmbeddingService, create_embedding_service
from app.retrieval.dense import dense_search
from app.schemas.search import SearchHit, SearchRequest, SearchResponse

router = APIRouter()


@lru_cache
def get_embedding_service() -> EmbeddingService:
    return create_embedding_service()


@router.post("/search")
def search(
    request: SearchRequest,
    session: Annotated[Session, Depends(get_db)],
    service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> SearchResponse:
    results = dense_search(
        session,
        service,
        request.query,
        top_k=request.top_k,
        document_ids=request.document_ids,
    )
    return SearchResponse(results=[SearchHit.model_validate(hit) for hit in results])
