"""разбор поля «Что мы упустили» в пункты ТЗ (D-082)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    kind = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    with op.batch_alter_table("brief_profiles") as b:
        b.add_column(sa.Column("notes", kind, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("brief_profiles") as b:
        b.drop_column("notes")
