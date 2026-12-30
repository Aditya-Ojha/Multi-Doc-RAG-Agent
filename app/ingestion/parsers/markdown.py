import re
from datetime import date
from pathlib import Path

from markdown_it import MarkdownIt

from app.ingestion.parsers.base import (
    Block,
    DocumentParser,
    ParsedContent,
    SectionTracker,
    read_text,
)

# a leading --- ... --- section whose first line looks like "key: value"
FRONT_MATTER = re.compile(r"\A---[ \t]*\n([\w-]+:.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)


def _split_front_matter(content: str) -> tuple[dict[str, str], str]:
    match = FRONT_MATTER.match(content)
    if not match:
        return {}, content
    fields = {}
    for line in match[1].split("\n"):
        key, separator, value = line.partition(":")
        if separator and value.strip():
            fields[key.strip().lower()] = value.strip().strip("\"'")
    # blank the lines instead of removing them, so line numbers stay correct
    return fields, "\n" * match[0].count("\n") + content[match.end() :]


def _iso_date(value: str | None) -> str | None:
    try:
        return date.fromisoformat(value or "").isoformat()
    except ValueError:
        return None


class MarkdownParser(DocumentParser):
    extensions = (".md", ".markdown")
    file_type = "md"

    def parse(self, path: Path) -> ParsedContent:
        front_matter, content = _split_front_matter(read_text(path))
        lines = content.split("\n")
        tokens = MarkdownIt("commonmark").enable("table").parse(content)
        sections = SectionTracker()
        blocks: list[Block] = []
        title: str | None = None

        for index, token in enumerate(tokens):
            # top-level blocks only, so nested items are not emitted twice
            if token.level != 0 or token.map is None:
                continue
            start, end = token.map
            if token.type == "heading_open":
                level = int(token.tag[1])
                text = tokens[index + 1].content.strip()
                if not text:
                    continue
                sections.enter(level, text)
                if level == 1 and title is None:
                    title = text
                kind = "heading"
            else:
                text = "\n".join(lines[start:end]).strip()
                kind = "table" if token.type == "table_open" else "text"
            if text:
                blocks.append(Block(text, kind, sections.path, line_number=start + 1))

        return ParsedContent(
            tuple(blocks),
            title=front_matter.get("title") or title,
            author=front_matter.get("author"),
            doc_type=front_matter.get("doc_type"),
            published_date=_iso_date(
                front_matter.get("published_date") or front_matter.get("date")
            ),
        )
