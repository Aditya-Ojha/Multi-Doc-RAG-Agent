import pytest

from app.ingestion.chunker import chunk_document
from app.ingestion.parsers.base import Block, DocumentMetadata, ParsedDocument


def _document(*blocks: Block) -> ParsedDocument:
    metadata = DocumentMetadata(
        document_id="doc_001",
        filename="guide.txt",
        title="Guide",
        author=None,
        doc_type=None,
        published_date=None,
        source="local_file",
        source_url=None,
        file_hash="hash",
        page_count=3,
    )
    return ParsedDocument(metadata, "guide.txt", "txt", blocks)


def test_chunk_document_keeps_section_and_page_metadata():
    document = _document(
        Block("First paragraph.", section_path=("Overview",), page_number=1),
        Block("Second paragraph.", section_path=("Overview",), page_number=2),
        Block("Different section.", section_path=("Details",), page_number=3),
    )

    chunks = chunk_document(document, max_tokens=5, overlap_tokens=0)

    assert [chunk.section for chunk in chunks] == ["Overview", "Overview", "Details"]
    assert [(chunk.page_start, chunk.page_end) for chunk in chunks] == [
        (1, 1),
        (2, 2),
        (3, 3),
    ]
    assert [chunk.chunk_index for chunk in chunks] == [0, 1, 2]
    assert [chunk.chunk_id for chunk in chunks] == [
        "chunk_001",
        "chunk_002",
        "chunk_003",
    ]
    assert all(chunk.document_id == "doc_001" for chunk in chunks)


def test_oversized_paragraph_splits_on_sentences_before_token_fallback():
    document = _document(
        Block(
            "One two three. four five six. Seven eight nine.",
            section_path=("Body",),
            page_number=2,
        )
    )

    chunks = chunk_document(document, max_tokens=4, overlap_tokens=0)

    assert [chunk.content for chunk in chunks] == [
        "One two three.",
        "four five six.",
        "Seven eight nine.",
    ]
    assert all(chunk.token_count <= 4 for chunk in chunks)


def test_oversized_sentence_is_split_to_respect_limit():
    chunks = chunk_document(
        _document(Block("one two three four five", page_number=1)),
        max_tokens=2,
        overlap_tokens=0,
    )

    assert [chunk.content for chunk in chunks] == ["one two", "three four", "five"]
    assert all(chunk.token_count <= 2 for chunk in chunks)


def test_chunk_document_applies_bounded_overlap():
    document = _document(
        Block("One two.", page_number=1),
        Block("Three four.", page_number=2),
        Block("Five six.", page_number=3),
    )

    chunks = chunk_document(document, max_tokens=5, overlap_tokens=2)

    assert [chunk.content for chunk in chunks] == [
        "One two.",
        "two.\n\nThree four.",
        "four.\n\nFive six.",
    ]
    assert [(chunk.page_start, chunk.page_end) for chunk in chunks] == [
        (1, 1),
        (1, 2),
        (2, 3),
    ]
    assert all(chunk.token_count <= 5 for chunk in chunks)


@pytest.mark.parametrize(
    ("max_tokens", "overlap_tokens"),
    [(0, 0), (5, -1), (5, 5)],
)
def test_chunk_document_rejects_invalid_limits(max_tokens, overlap_tokens):
    with pytest.raises(ValueError):
        chunk_document(
            _document(Block("Text.")),
            max_tokens=max_tokens,
            overlap_tokens=overlap_tokens,
        )
