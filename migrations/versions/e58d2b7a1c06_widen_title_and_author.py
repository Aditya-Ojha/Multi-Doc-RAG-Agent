"""allow long document titles and author lists

Revision ID: e58d2b7a1c06
Revises: c3a7e51f9b42
Create Date: 2026-12-31 13:10:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e58d2b7a1c06"
down_revision: str | Sequence[str] | None = "c3a7e51f9b42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch_op:
        batch_op.alter_column("title", existing_type=sa.String(255), type_=sa.Text())
        batch_op.alter_column("author", existing_type=sa.String(255), type_=sa.Text())


def downgrade() -> None:
    # Fails, rather than truncating, if longer values have been stored.
    with op.batch_alter_table("documents") as batch_op:
        batch_op.alter_column("title", existing_type=sa.Text(), type_=sa.String(255))
        batch_op.alter_column("author", existing_type=sa.Text(), type_=sa.String(255))
