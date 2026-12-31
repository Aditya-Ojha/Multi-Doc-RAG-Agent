import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import EMBEDDING_DIMENSION
from app.db.models import Base, Chunk, Document
from app.embedding.indexer import embed_pending_chunks
from app.embedding.service import EmbeddingService, split_windows


class FakeEncoder:
    model_name = "fake"
    dimension = EMBEDDING_DIMENSION
    query_prefix = "query: "

    def __init__(self, errors=(), max_batch=None):
        self.errors = list(errors)
        self.max_batch = max_batch
        self.batches = []

    def encode(self, texts):
        self.batches.append(list(texts))
        if self.max_batch and len(texts) > self.max_batch:
            raise RuntimeError("CUDA out of memory")
        if self.errors:
            raise self.errors.pop(0)
        return [[float(len(text))] * self.dimension for text in texts]


def make_service(encoder, **options):
    return EmbeddingService(encoder, sleep=lambda _: None, **options)


def test_transient_errors_are_retried_with_backoff():
    delays = []
    encoder = FakeEncoder(errors=[OSError(), RuntimeError()])
    service = EmbeddingService(encoder, max_retries=2, sleep=delays.append)

    assert len(service.embed_documents(["a"])) == 1
    assert delays == [1.0, 2.0]


@pytest.mark.parametrize(
    ("error", "calls"), [(RuntimeError(), 3), (ValueError(), 1)]
)
def test_persistent_and_permanent_errors_are_raised(error, calls):
    encoder = FakeEncoder(errors=[error] * 3)

    with pytest.raises(type(error)):
        make_service(encoder, max_retries=2).embed_documents(["a"])
    assert len(encoder.batches) == calls


def test_out_of_memory_batch_is_split_and_order_is_kept():
    encoder = FakeEncoder(max_batch=1)
    service = make_service(encoder, batch_size=4, max_retries=0)

    vectors = service.embed_documents(["a", "bb", "ccc"])

    assert [vector[0] for vector in vectors] == [1.0, 2.0, 3.0]


def test_windows_respect_limit_and_word_boundaries():
    assert split_windows([0, 1, 1, 2, 3], 2) == [(0, 1), (1, 3), (3, 5)]
    # A single word longer than the limit has to be cut.
    assert split_windows([0, 0, 0], 2) == [(0, 2), (2, 3)]


def test_indexing_resumes_after_a_failed_batch():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory.begin() as session:
        document = Document(document_id="doc", title="Title")
        document.chunks = [
            Chunk(chunk_id=f"c{i}", chunk_index=i, content="text", token_count=1)
            for i in range(3)
        ]
        session.add(document)

    encoder = FakeEncoder(errors=[ValueError()])
    service = make_service(encoder, batch_size=2)

    first = embed_pending_chunks(session_factory, service)
    second = embed_pending_chunks(session_factory, service)
    third = embed_pending_chunks(session_factory, service)

    assert (first.embedded, first.failed) == (1, 2)
    assert (second.embedded, second.failed) == (2, 0)
    assert third.embedded == 0
    with session_factory() as session:
        assert set(session.scalars(select(Chunk.embedding_model))) == {"fake"}
