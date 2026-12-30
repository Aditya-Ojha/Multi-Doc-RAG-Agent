"""add idempotent document and chunk storage

Revision ID: 91f26a6c2d10
Revises: 4beb457285f4
Create Date: 2026-12-30 17:35:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91f26a6c2d10"
down_revision: str | Sequence[str] | None = "4beb457285f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch_op:
        batch_op.add_column(
            sa.Column("document_id", sa.String(length=68), nullable=True),
        )
        batch_op.add_column(
            sa.Column("file_hash", sa.String(length=64), nullable=True),
        )
        batch_op.add_column(
            sa.Column("filename", sa.String(length=255), nullable=True),
        )
        batch_op.add_column(sa.Column("author", sa.String(length=255)))
        batch_op.add_column(sa.Column("doc_type", sa.String(length=100)))
        batch_op.add_column(sa.Column("published_date", sa.String(length=10)))
        batch_op.add_column(sa.Column("source", sa.String(length=100)))
        batch_op.add_column(sa.Column("source_url", sa.Text()))
        batch_op.add_column(sa.Column("file_type", sa.String(length=16)))
        batch_op.add_column(sa.Column("page_count", sa.Integer()))
    op.execute(
        "UPDATE documents "
        "SET document_id = 'legacy_' || CAST(id AS VARCHAR) "
        "WHERE document_id IS NULL"
    )
    with op.batch_alter_table("documents") as batch_op:
        batch_op.alter_column("document_id", existing_type=sa.String(length=68), nullable=False)
        batch_op.create_index(
            "ix_documents_document_id", ["document_id"], unique=True
        )
        batch_op.create_unique_constraint(
            "uq_documents_file_hash", ["file_hash"]
        )

    op.create_table(
        "chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.String(length=68), nullable=False),
        sa.Column("chunk_id", sa.String(length=32), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=True),
        sa.Column("page_end", sa.Integer(), nullable=True),
        sa.Column("section", sa.Text(), nullable=True),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.document_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "chunk_id"),
        sa.UniqueConstraint("document_id", "chunk_index"),
    )
    op.create_index("ix_chunks_document_id", "chunks", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_chunks_document_id", table_name="chunks")
    op.drop_table("chunks")
    with op.batch_alter_table("documents") as batch_op:
        batch_op.drop_constraint(
            "uq_documents_file_hash", type_="unique"
        )
        batch_op.drop_index("ix_documents_document_id")
        for column in (
            "page_count",
            "file_type",
            "source_url",
            "source",
            "published_date",
            "doc_type",
            "author",
            "filename",
            "file_hash",
            "document_id",
        ):
            batch_op.drop_column(column)
