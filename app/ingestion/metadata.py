import csv
import hashlib
import re
from pathlib import Path

# manifest column -> metadata field
MANIFEST_COLUMNS = {
    "title": "title",
    "authors": "author",
    "document_type": "doc_type",
    "publication_date": "published_date",
    "source_url": "source_url",
}


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def normalize_doc_type(value: str | None) -> str | None:
    """Turn a label such as 'Working Paper' into 'working_paper'."""
    return re.sub(r"[^a-z0-9]+", "_", (value or "").lower()).strip("_") or None


def load_manifest(path: str | Path) -> dict[str, dict[str, str]]:
    """Read a corpus manifest into {filename: metadata fields}."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return {
            row["pdf_file"]: {
                field: row[column].strip()
                for column, field in MANIFEST_COLUMNS.items()
                if row[column].strip()
            }
            for row in csv.DictReader(handle)
        }
