import re
from dataclasses import dataclass

from app.ingestion.parsers.base import ParsedDocument

_TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_SENTENCE_BOUNDARY = re.compile(r'(?<=[.!?])\s+(?=["\'(]*\w)')


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    chunk_index: int
    content: str
    page_start: int | None
    page_end: int | None
    section: str | None
    token_count: int


@dataclass(frozen=True)
class _Piece:
    text: str
    page_number: int | None


def _token_count(text: str) -> int:
    """Count word-like and punctuation tokens as a dependency-free estimate."""
    return len(_TOKEN.findall(text))


def _split_by_tokens(text: str, limit: int) -> list[str]:
    matches = list(_TOKEN.finditer(text))
    if len(matches) <= limit:
        return [text]

    pieces: list[str] = []
    for start in range(0, len(matches), limit):
        first = matches[start].start()
        last = matches[min(start + limit, len(matches)) - 1].end()
        pieces.append(text[first:last].strip())
    return pieces


def _paragraph_pieces(text: str, page_number: int | None, limit: int) -> list[_Piece]:
    pieces: list[_Piece] = []
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    for paragraph in paragraphs:
        if _token_count(paragraph) <= limit:
            pieces.append(_Piece(paragraph, page_number))
            continue

        sentences = [
            sentence.strip()
            for sentence in _SENTENCE_BOUNDARY.split(paragraph)
            if sentence.strip()
        ]
        for sentence in sentences:
            pieces.extend(
                _Piece(part, page_number)
                for part in _split_by_tokens(sentence, limit)
            )
    return pieces


def _tail(text: str, limit: int) -> str:
    matches = list(_TOKEN.finditer(text))
    if not matches or limit <= 0:
        return ""
    first = matches[max(0, len(matches) - limit)].start()
    tail = text[first:].strip()
    if not _TOKEN.match(tail).group().isalnum():
        return ""
    return tail


def _overlap_pieces(pieces: list[_Piece], limit: int) -> list[_Piece]:
    overlap: list[_Piece] = []
    remaining = limit
    for piece in reversed(pieces):
        count = _token_count(piece.text)
        if count <= remaining:
            overlap.append(piece)
            remaining -= count
        else:
            tail = _tail(piece.text, remaining)
            if tail:
                overlap.append(_Piece(tail, piece.page_number))
            break
        if remaining == 0:
            break
    return list(reversed(overlap))


def _content(pieces: list[_Piece]) -> str:
    return "\n\n".join(piece.text for piece in pieces)


def _section_name(section_path: tuple[str, ...]) -> str | None:
    return " > ".join(section_path) or None


def chunk_document(
    document: ParsedDocument,
    *,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> tuple[Chunk, ...]:
    """Split a parsed document by section, paragraph, and sentence.

    Token counts are deterministic estimates based on words and punctuation,
    not counts from a model-specific tokenizer.
    """
    if max_tokens < 1:
        raise ValueError("max_tokens must be at least 1")
    if overlap_tokens < 0 or overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be between 0 and max_tokens - 1")

    sections: list[tuple[tuple[str, ...], list[_Piece]]] = []
    for block in document.blocks:
        if not sections or sections[-1][0] != block.section_path:
            sections.append((block.section_path, []))
        sections[-1][1].extend(
            _paragraph_pieces(block.text, block.page_number, max_tokens)
        )

    chunk_data: list[tuple[str, int | None, int | None, str | None, int]] = []
    for section_path, pieces in sections:
        section = _section_name(section_path)
        current_pieces: list[_Piece] = []

        for piece in pieces:
            if not piece.text:
                continue
            candidate_pieces = [*current_pieces, piece]
            candidate = _content(candidate_pieces)
            if _token_count(candidate) <= max_tokens:
                current_pieces = candidate_pieces
                continue

            if current_pieces:
                content = _content(current_pieces)
                page_numbers = [
                    part.page_number
                    for part in current_pieces
                    if part.page_number is not None
                ]
                chunk_data.append(
                    (
                        content,
                        min(page_numbers) if page_numbers else None,
                        max(page_numbers) if page_numbers else None,
                        section,
                        _token_count(content),
                    )
                )

            available_overlap = min(overlap_tokens, max_tokens - _token_count(piece.text))
            current_pieces = _overlap_pieces(current_pieces, available_overlap)
            current_pieces.append(piece)

        if current_pieces:
            content = _content(current_pieces)
            page_numbers = [
                piece.page_number
                for piece in current_pieces
                if piece.page_number is not None
            ]
            chunk_data.append(
                (
                    content,
                    min(page_numbers) if page_numbers else None,
                    max(page_numbers) if page_numbers else None,
                    section,
                    _token_count(content),
                )
            )

    return tuple(
        Chunk(
            chunk_id=f"chunk_{index + 1:03d}",
            document_id=document.metadata.document_id,
            chunk_index=index,
            content=content,
            page_start=page_start,
            page_end=page_end,
            section=section,
            token_count=token_count,
        )
        for index, (content, page_start, page_end, section, token_count) in enumerate(
            chunk_data
        )
    )
