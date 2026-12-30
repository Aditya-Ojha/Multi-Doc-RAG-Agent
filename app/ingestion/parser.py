from collections.abc import Mapping
from pathlib import Path

from app.ingestion.cleaner import clean_blocks
from app.ingestion.metadata import file_sha256, normalize_doc_type
from app.ingestion.parsers.base import (
    DocumentMetadata,
    DocumentParser,
    ParsedDocument,
)
from app.ingestion.parsers.docx import DocxParser
from app.ingestion.parsers.markdown import MarkdownParser
from app.ingestion.parsers.pdf import PdfParser
from app.ingestion.parsers.text import TextParser

_PARSERS: dict[str, DocumentParser] = {
    extension: parser
    for parser in (PdfParser(), DocxParser(), TextParser(), MarkdownParser())
    for extension in parser.extensions
}


class UnsupportedFileTypeError(ValueError):
    pass


def parse_document(
    path: str | Path,
    *,
    source: str = "local_file",
    catalog: Mapping[str, str] | None = None,
) -> ParsedDocument:
    """Parse a file. Values in `catalog` override those found inside the file."""
    path = Path(path)
    catalog = catalog or {}
    parser = _PARSERS.get(path.suffix.lower())
    if parser is None:
        supported = ", ".join(sorted(_PARSERS))
        raise UnsupportedFileTypeError(
            f"Cannot parse '{path.name}'. Supported types: {supported}"
        )

    content = parser.parse(path)
    file_hash = file_sha256(path)
    fallback_title = path.stem.replace("_", " ").replace("-", " ")
    metadata = DocumentMetadata(
        document_id=f"doc_{file_hash}",
        filename=path.name,
        title=catalog.get("title") or content.title or fallback_title,
        author=catalog.get("author") or content.author,
        doc_type=normalize_doc_type(catalog.get("doc_type") or content.doc_type),
        published_date=catalog.get("published_date") or content.published_date,
        source=source,
        source_url=catalog.get("source_url"),
        file_hash=file_hash,
        page_count=content.page_count,
    )
    blocks = clean_blocks(content.blocks)
    return ParsedDocument(metadata, str(path), parser.file_type, blocks, content.warnings)
