import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.ingestion.parsers.base import (
    Block,
    DocumentParser,
    ParsedContent,
    SectionTracker,
)

MARGIN = 0.08  # top and bottom share of a page where headers and footers live
HEADING_SCALE = 1.15  # this much larger than body text counts as a heading
MAX_HEADING_CHARS = 150
BOLD_FLAG = 16


@dataclass
class _Segment:
    """Consecutive lines of one PDF text block that share a font style."""

    text: str
    size: float
    bold: bool
    page_number: int
    page_label: str | None
    in_margin: bool


class PdfParser(DocumentParser):
    extensions = (".pdf",)

    file_type = "pdf"

    def parse(self, path: Path) -> ParsedContent:
        with pymupdf.open(path) as pdf:
            segments, empty_pages = _extract(pdf)
            page_count = pdf.page_count
            info = pdf.metadata or {}
        title = (info.get("title") or "").strip()
        if title == "World Bank Document":  # placeholder in this corpus
            title = ""
        # The PDF creation date is not a publication date, so it is not used.
        author = (info.get("author") or "").strip()

        segments = _drop_headers_and_footers(segments)
        body_size = _body_size(segments)
        levels = _heading_levels(segments, body_size)
        sections = SectionTracker()
        blocks: list[Block] = []

        for segment in segments:
            kind = "text"
            if _is_heading(segment, body_size):
                kind = "heading"
                sections.enter(levels[segment.size], segment.text)
            blocks.append(
                Block(
                    segment.text,
                    kind,
                    sections.path,
                    segment.page_number,
                    segment.page_label,
                )
            )

        warnings = ()
        if empty_pages:
            warnings = (f"No text on pages {empty_pages}; they may need OCR.",)
        return ParsedContent(
            tuple(blocks),
            title=title or None,
            author=author or None,
            page_count=page_count,
            warnings=warnings,
        )


def _extract(pdf: pymupdf.Document) -> tuple[list[_Segment], list[int]]:
    segments: list[_Segment] = []
    empty_pages: list[int] = []

    for page_number, page in enumerate(pdf, start=1):
        label = page.get_label() or None
        height = page.rect.height
        found = False
        for block in page.get_text("dict")["blocks"]:
            if block["type"] != 0:  # skip images
                continue
            previous: _Segment | None = None
            for line in block["lines"]:
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                text = " ".join("".join(s["text"] for s in line["spans"]).split())
                # the style covering most characters wins
                main = max(spans, key=lambda s: len(s["text"]))
                size = round(main["size"] * 2) / 2
                bold = all(
                    s["flags"] & BOLD_FLAG or "bold" in s["font"].lower() for s in spans
                )
                _, y0, _, y1 = line["bbox"]
                in_margin = y1 < height * MARGIN or y0 > height * (1 - MARGIN)
                found = True

                if previous and (previous.size, previous.bold) == (size, bold):
                    previous.text += f" {text}"
                    previous.in_margin &= in_margin
                else:
                    previous = _Segment(
                        text, size, bold, page_number, label, in_margin
                    )
                    segments.append(previous)
        if not found:
            empty_pages.append(page_number)

    return segments, empty_pages


def _signature(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower())


def _drop_headers_and_footers(segments: list[_Segment]) -> list[_Segment]:
    pages: dict[str, set[int]] = {}
    for s in segments:
        if s.in_margin:
            pages.setdefault(_signature(s.text), set()).add(s.page_number)

    def is_noise(s: _Segment) -> bool:
        if not s.in_margin:
            return False
        page_number_only = re.fullmatch(r"\d+|[ivxlc]+", s.text.lower())
        return bool(page_number_only) or len(pages[_signature(s.text)]) >= 3

    return [s for s in segments if not is_noise(s)]


def _body_size(segments: list[_Segment]) -> float:
    sizes: Counter[float] = Counter()
    for s in segments:
        sizes[s.size] += len(s.text)
    return sizes.most_common(1)[0][0] if sizes else 0.0


def _is_heading(segment: _Segment, body_size: float) -> bool:
    text = segment.text
    if len(text) > MAX_HEADING_CHARS or not re.search(r"[^\W\d_]{3}", text):
        return False
    if segment.size >= body_size * HEADING_SCALE:
        return True
    return segment.bold and segment.size >= body_size and not text.endswith(".")


def _heading_levels(segments: list[_Segment], body_size: float) -> dict[float, int]:
    sizes = {s.size for s in segments if _is_heading(s, body_size)}
    return {size: level for level, size in enumerate(sorted(sizes, reverse=True), 1)}
