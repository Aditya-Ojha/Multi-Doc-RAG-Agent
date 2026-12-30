from pathlib import Path

from app.ingestion.parsers.base import Block, DocumentParser, ParsedContent, read_text


class TextParser(DocumentParser):
    extensions = (".txt",)

    file_type = "txt"

    def parse(self, path: Path) -> ParsedContent:
        content = read_text(path)
        paged = "\f" in content  # only form feeds mark real pages in plain text
        blocks: list[Block] = []
        line_number = 1

        for page_number, page in enumerate(content.split("\f"), start=1):
            paragraph: list[str] = []
            start = line_number
            for line in [*page.split("\n"), ""]:
                if line.strip():
                    if not paragraph:
                        start = line_number
                    paragraph.append(line.strip())
                elif paragraph:
                    blocks.append(
                        Block(
                            text="\n".join(paragraph),
                            page_number=page_number if paged else None,
                            line_number=start,
                        )
                    )
                    paragraph = []
                line_number += 1
            # neither the sentinel nor the form feed is a real newline
            line_number -= 2

        page_count = content.rstrip().count("\f") + 1 if paged else None
        return ParsedContent(tuple(blocks), page_count=page_count)
