from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal


@dataclass(frozen=True)
class Block:
    """One heading, paragraph or table, plus everything needed to cite it."""

    text: str
    kind: Literal["heading", "text", "table"] = "text"
    section_path: tuple[str, ...] = ()
    page_number: int | None = None  # physical page, starting at 1
    page_label: str | None = None  # number printed on the page, e.g. "iv"
    line_number: int | None = None  # for formats without pages


@dataclass(frozen=True)
class ParsedContent:
    """What a format parser can learn from the inside of a file."""

    blocks: tuple[Block, ...]
    title: str | None = None
    author: str | None = None
    doc_type: str | None = None
    published_date: str | None = None
    page_count: int | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocumentMetadata:
    document_id: str
    filename: str
    title: str
    author: str | None
    doc_type: str | None
    published_date: str | None  # ISO format, YYYY-MM-DD
    source: str
    source_url: str | None
    file_hash: str  # SHA-256 of the file's bytes
    page_count: int | None


@dataclass(frozen=True)
class ParsedDocument:
    metadata: DocumentMetadata
    path: str
    file_type: str
    blocks: tuple[Block, ...]
    warnings: tuple[str, ...] = ()


class SectionTracker:
    """Keeps the chain of headings that the current position sits under."""

    def __init__(self) -> None:
        self._stack: list[tuple[int, str]] = []

    def enter(self, level: int, title: str) -> None:
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, title))

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(title for _, title in self._stack)


class DocumentParser(ABC):
    extensions: ClassVar[tuple[str, ...]]
    file_type: ClassVar[str]

    @abstractmethod
    def parse(self, path: Path) -> ParsedContent: ...


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return path.read_text(encoding="cp1252", errors="replace")
