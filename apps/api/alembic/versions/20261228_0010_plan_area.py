"""площадь квартиры и балкона со слов клиента у источника плана (D-111)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("plan_sources") as b:
        b.add_column(sa.Column("area_m2", sa.Float(), nullable=True))
        b.add_column(sa.Column("balcony_m2", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("plan_sources") as b:
        b.drop_column("balcony_m2")
        b.drop_column("area_m2")
