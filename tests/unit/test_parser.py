import hashlib

import pymupdf
import pytest
from docx import Document

from app.ingestion.cleaner import TextCleaner, clean_blocks, clean_text
from app.ingestion.metadata import load_manifest
from app.ingestion.parser import UnsupportedFileTypeError, parse_document
from app.ingestion.parsers.base import Block


def test_pdf_keeps_pages_and_sections_and_drops_running_header(tmp_path):
    pdf = pymupdf.open()
    for number in range(1, 4):
        page = pdf.new_page()
        page.insert_text((72, 30), "Annual Report")
        if number == 1:
            page.insert_text((72, 100), "Introduction", fontsize=20)
        page.insert_text((72, 140), f"Body text on page {number}.", fontsize=11)
    pdf.save(tmp_path / "a.pdf")

    blocks = parse_document(tmp_path / "a.pdf").blocks

    assert "Annual Report" not in [b.text for b in blocks]
    assert blocks[-1].page_number == 3
    assert blocks[-1].section_path == ("Introduction",)


def test_markdown_nests_sections_and_ignores_hash_in_code(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("# A\n\n## B\n\n```\n# not a heading\n```\n\n## C\n\ntext\n")

    blocks = parse_document(path).blocks

    assert blocks[2].section_path == ("A", "B")
    assert blocks[-1].section_path == ("A", "C")
    assert blocks[-1].line_number == 11


def test_docx_keeps_headings_and_table_order(tmp_path):
    document = Document()
    document.add_heading("Results", level=1)
    document.add_table(rows=1, cols=2).rows[0].cells[0].text = "GDP"
    document.save(tmp_path / "a.docx")

    table = parse_document(tmp_path / "a.docx").blocks[-1]

    assert (table.kind, table.section_path) == ("table", ("Results",))
    assert table.page_number is None


def test_text_tracks_lines_and_form_feed_pages(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("one\n\ntwo\n\fthree\n")

    blocks = parse_document(path).blocks

    assert [(b.page_number, b.line_number) for b in blocks] == [(1, 1), (1, 3), (2, 4)]


def test_metadata_prefers_manifest_and_identifies_file_by_content(tmp_path):
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 100), "Body")
    pdf.new_page()  # blank pages still count
    pdf.set_metadata({"title": "Embedded title", "author": "Embedded author"})
    pdf.save(tmp_path / "a.pdf")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "pdf_file,title,authors,document_type,publication_date,source_url\n"
        "a.pdf,Catalog title,,Working Paper,2010-01-01,http://example.org/a\n"
    )

    metadata = parse_document(
        tmp_path / "a.pdf",
        source="public_dataset",
        catalog=load_manifest(manifest)["a.pdf"],
    ).metadata

    digest = hashlib.sha256((tmp_path / "a.pdf").read_bytes()).hexdigest()
    assert (metadata.file_hash, metadata.document_id) == (digest, f"doc_{digest}")
    assert (metadata.title, metadata.author) == ("Catalog title", "Embedded author")
    assert (metadata.doc_type, metadata.published_date) == (
        "working_paper",
        "2010-01-01",
    )
    assert metadata.page_count == 2


def test_markdown_front_matter_becomes_metadata_not_content(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("---\ntitle: Guide\ndate: 2025-03-12\n---\n# Intro\n")

    document = parse_document(path)

    assert document.metadata.title == "Guide"
    assert document.metadata.published_date == "2025-03-12"
    assert [(b.text, b.line_number) for b in document.blocks] == [("Intro", 5)]


def test_unsupported_type_is_rejected(tmp_path):
    with pytest.raises(UnsupportedFileTypeError):
        parse_document(tmp_path / "a.doc")


def test_clean_text_normalizes_whitespace_and_broken_lines():
    assert (
        clean_text("  Annual   Report\r\nThis is a bro-\r\nken  line.\r\n\r\n")
        == "Annual Report\nThis is a broken line."
    )
    assert TextCleaner().clean_text("A\u00adB  C") == "AB C"


def test_nul_characters_are_replaced_in_text_and_section_names():
    block = Block("National\x00\x00level", section_path=("Local\x00level",))

    cleaned = clean_blocks((block,))[0]

    assert cleaned.text == "National level"
    assert cleaned.section_path == ("Local level",)


def test_clean_blocks_removes_empty_duplicate_and_repeated_content():
    blocks = tuple(
        Block("Annual Report", page_number=page)
        for page in range(1, 4)
    ) + (
        Block("Body text.", page_number=1),
        Block("", page_number=2),
        Block("Body text!", page_number=3),
    )

    cleaned = clean_blocks(blocks)

    assert [block.text for block in cleaned] == ["Body text."]
