"""расстановки, выбранные дизайнером (D-092)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    kind = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    with op.batch_alter_table("generation_jobs") as b:
        b.add_column(sa.Column("layout_picks", kind, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("generation_jobs") as b:
        b.drop_column("layout_picks")
