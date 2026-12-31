from pydantic import BaseModel, ConfigDict, Field

from app.retrieval.dense import MAX_TOP_K


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=MAX_TOP_K)
    document_ids: list[str] | None = None


class SearchHit(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: str
    chunk_id: str
    title: str
    filename: str | None
    section: str | None
    page_start: int | None
    page_end: int | None
    content: str
    score: float


class SearchResponse(BaseModel):
    results: list[SearchHit]
