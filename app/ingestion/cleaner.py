import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

from app.ingestion.parsers.base import Block


_OCR_REPLACEMENTS = {
    # PostgreSQL cannot store NUL. PDFs use it for unmapped glyphs, often spaces.
    "\x00": " ",
    "\ufeff": "",
    "\u00ad": "",
    "\ufffd": "",
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
}


def _signature(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"\d+", "#", text)
    return re.sub(r"\W+", " ", text).strip()


def _duplicate_signature(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\W+", " ", text).strip()


def clean_text(text: str) -> str:
    """Normalize whitespace, OCR punctuation, and broken line wraps."""
    if not text:
        return ""

    text = unicodedata.normalize("NFKC", text)
    for source, replacement in _OCR_REPLACEMENTS.items():
        text = text.replace(source, replacement)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    lines = text.split("\n")
    cleaned: list[str] = []
    for line in lines:
        line = line.strip()
        if not line:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
            continue

        if cleaned and cleaned[-1] and cleaned[-1][-1] == "-":
            cleaned[-1] = cleaned[-1][:-1] + line.lstrip()
            continue

        if cleaned and cleaned[-1] and not cleaned[-1][-1] in ".!?;:)]}":
            previous = cleaned[-1]
            bullet = re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+", line)
            starts_lowercase = bool(re.match(r"[a-z]", line))
            if not bullet and starts_lowercase and len(previous) < 500:
                cleaned[-1] = previous + " " + line
                continue

        cleaned.append(line)

    result = "\n".join(cleaned).strip()
    result = re.sub(r"\n[ \t]*\n", "\n\n", result)
    result = re.sub(r"[ \t]+", " ", result)
    result = re.sub(r" +([,.;!?])", r"\1", result)
    return result


def remove_duplicate_blocks(blocks: Iterable[Block]) -> tuple[Block, ...]:
    """Remove exact or normalized duplicate blocks while retaining the first."""
    unique: list[Block] = []
    seen: set[str] = set()
    for block in blocks:
        text = clean_text(block.text)
        if not text:
            continue
        signature = _duplicate_signature(text)
        if not signature or signature in seen:
            continue
        seen.add(signature)
        unique.append(
            Block(
                text=text,
                kind=block.kind,
                section_path=tuple(
                    title.replace("\x00", " ") for title in block.section_path
                ),
                page_number=block.page_number,
                page_label=block.page_label,
                line_number=block.line_number,
            )
        )
    return tuple(unique)


def remove_repeated_headers_and_footers(
    blocks: Iterable[Block],
    *,
    minimum_pages: int = 3,
) -> tuple[Block, ...]:
    """Drop short repeated blocks that occur across several physical pages."""
    block_list = list(blocks)
    counts: Counter[str] = Counter()
    page_sets: dict[str, set[int]] = {}

    for block in block_list:
        text = clean_text(block.text)
        if (
            not text
            or block.kind != "text"
            or len(text) > 200
            or re.search(r"\d", text)
        ):
            continue
        signature = _signature(text)
        if not signature:
            continue
        counts[signature] += 1
        if block.page_number is not None:
            page_sets.setdefault(signature, set()).add(block.page_number)

    repeated = {
        signature
        for signature, count in counts.items()
        if count >= minimum_pages
        or len(page_sets.get(signature, set())) >= minimum_pages
    }
    return tuple(
        block
        for block in block_list
        if _signature(clean_text(block.text)) not in repeated
    )


def clean_blocks(blocks: Iterable[Block]) -> tuple[Block, ...]:
    """Clean block text, remove repeated chrome, duplicates, and empty blocks."""
    cleaned = remove_repeated_headers_and_footers(blocks)
    return remove_duplicate_blocks(cleaned)


class TextCleaner:
    def clean_text(self, text: str) -> str:
        return clean_text(text)

    def clean_blocks(self, blocks: Iterable[Block]) -> tuple[Block, ...]:
        return clean_blocks(blocks)


# Small aliases make the cleaner convenient for callers using descriptive names.
deduplicate_blocks = remove_duplicate_blocks
deduplicate_content = remove_duplicate_blocks