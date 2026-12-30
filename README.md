# Multi-Doc RAG

## Logging

The CLI and Alembic migrations write one JSON object per log event to stderr.
Each event includes a UTC `timestamp`, `level`, `logger`, and `message`.
Additional values passed with Python logging's `extra` argument appear under
`fields`; exception and stack information are included when present.
Keep credentials, document contents, and other sensitive data out of log messages
and fields.

Set `LOG_LEVEL` to `DEBUG`, `INFO` (the default), `WARNING`, `ERROR`, or
`CRITICAL` to control verbosity. Invalid values stop startup.

## Health check

Run the API with `uv run uvicorn app.main:app`. The `GET /health` endpoint
returns `{"status": "ok"}` when the application is available.

## Document parsing

`parse_document(path)` in `app/ingestion/parser.py` reads `.pdf`, `.docx`,
`.txt`, `.md` and `.markdown` files into a `ParsedDocument`: metadata, warnings,
and ordered blocks that each carry a section path and, where the format allows,
a page or line number.

Metadata holds `document_id` (derived from the file hash), `filename`, `title`,
`author`, `doc_type`, `published_date`, `source`, `source_url`, `file_hash` and
`page_count`. Unknown values are `None`. Catalog values override those embedded
in the file:

```python
catalog = load_manifest("data/raw/worldbank_corpus/manifest.csv")
document = parse_document(path, source="public_dataset", catalog=catalog.get(path.name))
```

- PDF headings are inferred from font size and weight, so they are approximate.
- DOCX has no fixed pages. Headings need Word's Heading or Title styles.
- Scanned pages are reported in `warnings`; OCR is not included.

## Structure-aware chunking

`chunk_document(document)` in `app/ingestion/chunker.py` creates ordered chunks
from a `ParsedDocument`. It keeps chunks within the same section, combines
paragraphs where they fit, splits oversized paragraphs at sentence boundaries,
and falls back to token-sized pieces for a single oversized sentence. Chunks
carry the document ID, stable per-document chunk ID and index, section
breadcrumb, physical page range when available, and token count. The defaults
are 500 estimated tokens and 50 tokens of overlap; both can be configured.
Token counts are deterministic word-and-punctuation estimates, not counts from
a model-specific tokenizer.

## Idempotent ingestion

`ingest_document(path, session)` in `app/ingestion/pipeline.py` persists a
parsed document and its chunks in one database transaction. It uses the full
SHA-256 of the file bytes as the deduplication key: uploading the same bytes
again returns the existing document and chunk count without inserting chunks
again. The document and chunk tables enforce unique document hashes and unique
chunk indexes per document, including when duplicate ingestions race.

Changed file bytes currently produce a new content-addressed document. Updating
an existing logical document in place would require a stable source identifier,
which the application does not currently have. There is not yet an HTTP upload
endpoint; this ingestion function is the persistence entry point for one.

## Tests

Run the test suite with `uv run --group dev pytest`.