"""этап и время шагов распознавания, предложенная страница PDF (SPEC 5.3, 9)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    kind = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    with op.batch_alter_table("recognition_jobs") as b:
        b.add_column(sa.Column("stage", sa.String(20), nullable=True))
        b.add_column(sa.Column("timings", kind, nullable=True))
    with op.batch_alter_table("plan_sources") as b:
        b.add_column(sa.Column("suggested_page", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("plan_sources") as b:
        b.drop_column("suggested_page")
    with op.batch_alter_table("recognition_jobs") as b:
        b.drop_column("timings")
        b.drop_column("stage")
