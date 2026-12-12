"""design review: заметка и отметки «решит дизайнер» у версии проекта (G7, задача 2)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column("designs", sa.Column("note", sa.Text(), nullable=False, server_default=""))
    op.add_column("designs", sa.Column("acknowledged", JSON, nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("designs", "acknowledged")
    op.drop_column("designs", "note")
