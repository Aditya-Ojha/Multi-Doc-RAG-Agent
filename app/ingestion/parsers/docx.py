import re
from pathlib import Path

from docx import Document
from docx.table import Table

from app.ingestion.parsers.base import (
    Block,
    DocumentParser,
    ParsedContent,
    SectionTracker,
)


class DocxParser(DocumentParser):
    """Word decides page breaks at render time, so page_number stays None."""

    extensions = (".docx",)

    file_type = "docx"

    def parse(self, path: Path) -> ParsedContent:
        document = Document(str(path))
        sections = SectionTracker()
        blocks: list[Block] = []
        properties = document.core_properties
        author = properties.author.strip()
        if author == "python-docx":  # default of generated files, not a person
            author = ""

        for item in document.iter_inner_content():  # paragraphs and tables, in order
            if isinstance(item, Table):
                rows = (" | ".join(c.text.strip() for c in r.cells) for r in item.rows)
                text = "\n".join(rows).strip()
                if text:
                    blocks.append(Block(text, "table", sections.path))
                continue

            text = item.text.strip()
            if not text:
                continue
            style = (item.style.name if item.style is not None else "") or ""
            heading = re.fullmatch(r"Heading (\d)", style)
            if heading or style == "Title":
                sections.enter(int(heading[1]) if heading else 0, text)
                blocks.append(Block(text, "heading", sections.path))
            else:
                blocks.append(Block(text, "text", sections.path))

        return ParsedContent(
            tuple(blocks),
            title=properties.title.strip() or None,
            author=author or None,
        )
