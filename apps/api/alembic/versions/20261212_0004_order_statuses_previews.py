"""order statuses previews: статусы заказа G7, превью листов, проверка, время выдачи

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
OLD_TO_NEW = {"in_work": "review", "done": "delivered"}


def upgrade() -> None:
    op.add_column("designs", sa.Column("previews", JSON, nullable=False, server_default="[]"))
    op.add_column("designs", sa.Column("note", sa.Text(), nullable=False, server_default=""))
    op.add_column("designs", sa.Column("acknowledged", JSON, nullable=False, server_default="[]"))
    op.add_column("orders", sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
    for old, new in OLD_TO_NEW.items():
        op.execute(
            sa.text("UPDATE orders SET status = :new WHERE status = :old").bindparams(
                old=old, new=new
            )
        )
    # заказы до генератора закрывали вручную: время выдачи неизвестно, ставим время заказа
    op.execute("UPDATE orders SET delivered_at = created_at WHERE status = 'delivered'")


def downgrade() -> None:
    for old, new in OLD_TO_NEW.items():
        op.execute(
            sa.text("UPDATE orders SET status = :old WHERE status = :new").bindparams(
                old=old, new=new
            )
        )
    op.execute(
        sa.text(
            "UPDATE orders SET status = 'in_work' WHERE status IN ('generating', 'approved', 'failed')"
        )
    )
    op.drop_column("orders", "delivered_at")
    op.drop_column("designs", "acknowledged")
    op.drop_column("designs", "note")
    op.drop_column("designs", "previews")
